package org.preetthee.mdstudio.engine

import org.preetthee.mdstudio.core.formatExifDate
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.time.LocalDateTime

/**
 * HEIC/HEIF Exif date support for the built-in engine. Mirrors the Python
 * engine's `heic_exif`: patch existing 20-byte slots when every target fits,
 * otherwise rebuild the Exif item payload (shrinking in place or inserting
 * overflow and shifting absolute extents), or create a new Exif item when the
 * container carries none.
 */
internal object HeicExif {
    private const val EXIF_ITEM_TYPE = "Exif"

    private fun out() = ByteArrayOutputStream()

    fun readDates(access: RandomAccess): Map<String, String> {
        val data = try {
            access.readAll()
        } catch (_: IOException) {
            return emptyMap()
        }
        val info = parseHeicContainer(data) ?: return emptyMap()
        val tiff = readExifTiff(data, info) ?: return emptyMap()
        return readTiffDates(tiff)
    }

    fun writeDates(
        access: RandomAccess,
        fileName: String,
        targets: List<Pair<String, LocalDateTime>>,
    ): List<String> {
        for ((tag, _) in targets) {
            if (tag !in TiffCore.DATE_TAGS) {
                return listOf("Error: Unknown tag '$tag' ($fileName)")
            }
        }
        val data = try {
            access.readAll()
        } catch (e: IOException) {
            return listOf("Error: ${e.message ?: e} ($fileName)")
        }
        val resolved = targets.map { (tag, dt) ->
            tag to formatExifDate(dt).toByteArray(Charsets.US_ASCII)
        }
        val info = parseHeicContainer(data)
            ?: return listOf("Error: Cannot parse the HEIF container ($fileName)")
        if (info.kind == "missing") {
            return createExifItem(access, data, info, resolved, fileName)
        }
        val entry = info.exif
            ?: return listOf("Error: Cannot parse the HEIF container ($fileName)")
        if (entry.dataRef != 0) {
            return listOf("Error: Exif item is not stored in this file ($fileName)")
        }
        if (entry.constMeth > 1) {
            return listOf("Error: Unsupported item construction method ${entry.constMeth} ($fileName)")
        }
        val noff = info.iloc.noff
        val nlen = info.iloc.nlen
        if (noff == 0 || nlen == 0) {
            return listOf("Error: Exif item has no usable extent fields ($fileName)")
        }

        val payloadOut = out()
        val spans = ArrayList<HeicBoxSpan>()
        for (idx in entry.extents.indices) {
            val absStart = extentAbs(info, entry, idx)
                ?: return listOf("Error: Exif item extent offset is unresolvable ($fileName)")
            val ln = entry.extents[idx].second
            if (absStart < 0 || ln < 0 || absStart + ln > data.size.toLong()) {
                return listOf("Error: Exif item extent runs past the end of the file ($fileName)")
            }
            spans.add(HeicBoxSpan(payloadOut.size(), absStart.toInt(), ln.toInt()))
            payloadOut.write(data, absStart.toInt(), ln.toInt())
        }
        val payload = payloadOut.toByteArray()

        val found = findTiffInPayload(payload)
            ?: return listOf("Error: Cannot parse the Exif item ($fileName)")
        val tiffOff = found.offset
        val tiff = found.tiff
        val parsed = parseTiff(tiff)
            ?: return listOf("Error: Cannot parse the Exif item ($fileName)")

        val classification = classifyTargets(parsed, resolved)
        return try {
            if (classification.allPatchable) {
                for (patch in classification.patches) {
                    val relLong = tiffOff.toLong() + patch.offset
                    if (relLong > Int.MAX_VALUE) {
                        return listOf("Error: Exif value slot crosses an extent boundary ($fileName)")
                    }
                    val absPos = payloadAbsPos(spans, relLong.toInt())
                        ?: return listOf("Error: Exif value slot crosses an extent boundary ($fileName)")
                    access.write(absPos.toLong(), patch.value)
                }
            } else {
                if (spans.size != 1) {
                    return listOf("Error: Exif item spans multiple extents and cannot be rewritten ($fileName)")
                }
                val newTiff = serializeTiff(parsed, classification.updates)
                val rebuilt = out()
                rebuilt.write(payload, 0, tiffOff)
                rebuilt.write(newTiff)
                rewritePayload(access, data, info, spans[0], rebuilt.toByteArray())
            }
            emptyList()
        } catch (e: IOException) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        } catch (e: Exception) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        }
    }

    private fun writeBeBuf(buf: ByteArray, pos: Int, width: Int, value: Long) {
        val bytes = beBytes(value, width)
        System.arraycopy(bytes, 0, buf, pos, width)
    }

    private fun bumpBoxSize(buf: ByteArray, pos: Int, header: Int, delta: Int) {
        val sizePos = if (header == 8) pos else pos + 8
        val width = if (header == 8) 4 else 8
        val current = readBeLong(buf, sizePos, width)
        writeBeBuf(buf, sizePos, width, current + delta)
    }

    private fun rewritePayload(
        access: RandomAccess,
        data: ByteArray,
        info: HeicContainer,
        span: HeicBoxSpan,
        newPayload: ByteArray,
    ) {
        val payloadPos = span.absStart
        val payloadLen = span.length
        val delta = newPayload.size - payloadLen
        val ilocInfo = info.iloc
        val noff = ilocInfo.noff
        val nlen = ilocInfo.nlen

        if (delta <= 0) {
            access.write(payloadPos.toLong(), newPayload)
            if (delta < 0) {
                val lenPos = info.exif!!.extFields[0].second
                access.write(lenPos.toLong(), beBytes((payloadLen + delta).toLong(), nlen))
            }
            return
        }

        val insertPos = payloadPos + payloadLen
        val buf = ByteArray(data.size + delta)
        System.arraycopy(data, 0, buf, 0, payloadPos)
        System.arraycopy(newPayload, 0, buf, payloadPos, newPayload.size)
        val tailLen = data.size - insertPos
        if (tailLen > 0) System.arraycopy(data, insertPos, buf, insertPos + delta, tailLen)

        val boxes = ArrayList<HeicBox>()
        info.mdat?.let { boxes.add(it) }
        info.idat?.let { boxes.add(it) }
        boxes.add(HeicBox(info.mpos, "meta", info.msize, info.mhdr))
        boxes.add(HeicBox(info.iinfPos, "iinf", info.iinfSize, info.iinfHdr))
        boxes.add(HeicBox(info.ilocPos, "iloc", info.ilocSize, info.ilocHdr))
        for (box in boxes) {
            if (box.offset + box.headerSize <= insertPos && insertPos <= box.offset + box.size) {
                bumpBoxSize(buf, box.offset, box.headerSize, delta)
            }
        }

        val shifted = { p: Int -> if (p >= insertPos) p + delta else p }

        for (entry in ilocInfo.entries.values) {
            for (idx in entry.extents.indices) {
                val off = entry.extents[idx].first
                var resolved = off + entry.base
                if (entry.constMeth == 1) {
                    val ids = info.idatStart ?: continue
                    resolved += ids
                } else if (entry.constMeth > 1) {
                    continue
                }
                if (resolved >= insertPos.toLong()) {
                    val offPos = entry.extFields[idx].first
                    writeBeBuf(buf, shifted(offPos), noff, off + delta)
                }
            }
        }
        val lenPos = info.exif!!.extFields[0].second
        writeBeBuf(buf, shifted(lenPos), nlen, (payloadLen + delta).toLong())
        access.writeAll(buf)
    }

    private fun createExifItem(
        access: RandomAccess,
        data: ByteArray,
        info: HeicContainer,
        resolved: List<Pair<String, ByteArray>>,
        fileName: String,
    ): List<String> {
        val ilocInfo = info.iloc
        val ver = ilocInfo.ver
        val noff = ilocInfo.noff
        val nlen = ilocInfo.nlen
        val nbas = ilocInfo.nbas
        val nind = ilocInfo.nind
        if (noff == 0 || nlen == 0) {
            return listOf("Error: iloc has no offset or length fields; cannot add an Exif item ($fileName)")
        }

        val updates = LinkedHashMap<Pair<Int, Int>, ByteArray>()
        for ((tag, value) in resolved) {
            val (ifdKey, tagNo) = TiffCore.DATE_TAGS[tag] ?: continue
            updates[ifdKey to tagNo] = value + byteArrayOf(0)
        }
        val payloadOut = out()
        payloadOut.write(beBytes(6, 4))
        payloadOut.write("Exif\u0000\u0000".toByteArray(Charsets.ISO_8859_1))
        payloadOut.write(buildMinimalTiff(updates))
        val payload = payloadOut.toByteArray()

        val items = info.iinf.items
        val newId = if (items.isNotEmpty()) (items.keys.maxOrNull() ?: 0) + 1 else 1

        val infeOut = out()
        infeOut.write(beBytes(20, 4))
        infeOut.write("infe".toByteArray(Charsets.ISO_8859_1))
        infeOut.write(byteArrayOf(2, 0, 0, 0))
        infeOut.write(beBytes(newId.toLong(), 2))
        infeOut.write(beBytes(0, 2))
        infeOut.write("Exif".toByteArray(Charsets.ISO_8859_1))
        val infe = infeOut.toByteArray()

        val entryOut = out()
        entryOut.write(beBytes(newId.toLong(), if (ver < 2) 2 else 4))
        if (ver == 1 || ver == 2) entryOut.write(beBytes(0, 2))
        entryOut.write(beBytes(0, 2))
        entryOut.write(ByteArray(nbas))
        entryOut.write(beBytes(1, 2))
        if (ver == 1 || ver == 2) entryOut.write(ByteArray(nind))
        val entryPrefixLen = entryOut.size()
        val payloadPos = data.size.toLong() + infe.size + entryPrefixLen + noff + nlen
        entryOut.write(beBytes(payloadPos, noff))
        entryOut.write(beBytes(payload.size.toLong(), nlen))
        val entry = entryOut.toByteArray()

        val iinfEnd = info.iinfPos + info.iinfSize
        val ilocEnd = info.ilocPos + info.ilocSize

        fun shiftAmount(p: Long): Int {
            var d = 0
            if (p >= iinfEnd.toLong()) d += infe.size
            if (p >= ilocEnd.toLong()) d += entry.size
            return d
        }

        fun shifted(p: Int): Int = p + shiftAmount(p.toLong())

        return try {
            val bufOut = out()
            if (iinfEnd <= ilocEnd) {
                bufOut.write(data, 0, iinfEnd)
                bufOut.write(infe)
                bufOut.write(data, iinfEnd, ilocEnd - iinfEnd)
                bufOut.write(entry)
                bufOut.write(data, ilocEnd, data.size - ilocEnd)
            } else {
                bufOut.write(data, 0, ilocEnd)
                bufOut.write(entry)
                bufOut.write(data, ilocEnd, iinfEnd - ilocEnd)
                bufOut.write(infe)
                bufOut.write(data, iinfEnd, data.size - iinfEnd)
            }
            bufOut.write(payload)
            val buf = bufOut.toByteArray()

            bumpBoxSize(buf, shifted(info.iinfPos), info.iinfHdr, infe.size)
            bumpBoxSize(buf, shifted(info.ilocPos), info.ilocHdr, entry.size)
            bumpBoxSize(buf, shifted(info.mpos), info.mhdr, infe.size + entry.size)

            val iinfCountPos = shifted(info.iinf.countPos)
            writeBeBuf(buf, iinfCountPos, info.iinf.countWidth, readBeLong(buf, iinfCountPos, info.iinf.countWidth) + 1)
            val ilocCountPos = shifted(info.iloc.countPos)
            writeBeBuf(buf, ilocCountPos, info.iloc.countWidth, readBeLong(buf, ilocCountPos, info.iloc.countWidth) + 1)

            val idatShift = if (info.idatStart != null) shiftAmount(info.idatStart.toLong()) else 0
            for (entryInfo in ilocInfo.entries.values) {
                for (idx in entryInfo.extents.indices) {
                    val off = entryInfo.extents[idx].first
                    val resolvedAbs: Long
                    val baseShift: Int
                    if (entryInfo.constMeth == 1) {
                        val ids = info.idatStart ?: continue
                        resolvedAbs = off + entryInfo.base + ids
                        baseShift = idatShift
                    } else if (entryInfo.constMeth > 1) {
                        continue
                    } else {
                        resolvedAbs = off + entryInfo.base
                        baseShift = 0
                    }
                    val d = shiftAmount(resolvedAbs) - baseShift
                    if (d != 0) {
                        val offPos = entryInfo.extFields[idx].first
                        writeBeBuf(buf, shifted(offPos), noff, off + d)
                    }
                }
            }
            access.writeAll(buf)
            emptyList()
        } catch (e: IOException) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        } catch (e: Exception) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        }
    }
}
