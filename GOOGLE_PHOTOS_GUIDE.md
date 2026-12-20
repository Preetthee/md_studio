# Google Photos Guide — fixing wrong dates in MD Studio

This guide walks through the exact problem MD Studio was built for:
**Google Photos shows the upload time ("now") or a wrong date instead of the
moment your screenshots and videos were actually created.**

It assumes nothing — follow the steps in order.

---

## 1. Why the wrong date appears

Google Photos decides which date to display from the metadata **inside** the
file when it is uploaded:

- If the file carries an embedded creation date (EXIF / QuickTime dates),
  Photos uses it.
- If that embedded date is missing or wrong, Photos falls back to the
  **upload time** — which is why everything looks like "today".

Windows, meanwhile, shows the **filesystem modified date**, which for your
captures is usually the true moment (the time the screenshot or recording
was written). When the two disagree, Photos and Explorer tell different
stories. That disagreement is what MD Studio fixes.

The original one-line fix this project automates:

```
exiftool "-AllDates<FileModifyDate" "-MediaCreateDate<FileModifyDate" -overwrite_original .
```

MD Studio does the same thing per file, but with a preview, a backup,
verification, and a history of what it did.

## 2. Fix a folder of screenshots or videos

1. **Open MD Studio** and go to **File Explorer**.
2. Click **Browse** and pick the folder with your media. Tick
   **Include subfolders** if your clips live in nested folders.
3. **(Optional but recommended)** click one file: the **Metadata Preview**
   under the file list compares the dates. Yellow rows mean the embedded
   date disagrees with the filesystem date — that is exactly the problem
   being fixed.
4. Go to **Monitor**.
5. Set **Copy from** to `FileModifyDate (filesystem)`.
6. Under **Copy into**, leave **all four** boxes ticked:
   `DateTimeOriginal`, `CreateDate`, `ModifyDate`, `MediaCreateDate`.
   This is the exact equivalent of the original exiftool command above.
7. Press **Start batch**.
8. Watch the activity log:
   - `Applied 3 tag(s), verified. MediaCreateDate not writable in PNG.`
     — success. PNG/JPEG files simply have no room for `MediaCreateDate`;
     the three dates Google Photos reads are fixed.
   - `Applied 4 tag(s), verified.` — success for videos (MP4/MOV).
   - `Destinations already match the source.` — already fixed earlier;
     nothing to do. Re-running is always safe.
   - You can **Pause** (finishes the current file) or **Cancel** at any time;
     neither leaves a file half-written.
9. When it finishes, open **History** to see the job summary, and
   **Export report** if you want a record.

## 3. What the app changed, and what it did not

- **Changed:** the embedded date tags inside each file (EXIF block for
  images, movie/track headers for videos).
- **Not changed:** the file's own Windows dates (modified/created/accessed),
  the image or video content, and the file names.
- **Backup:** before a file's first modification, a `.bak` copy is made next
  to it (for example `clip.mp4.bak`). It is created once and never
  overwritten, so the original metadata is always recoverable: to restore,
  delete the edited file and rename the `.bak` back. Delete `.bak` files
  once you are happy with the results (they cost the same disk space as the
  originals — turn the backup off in **Settings** if that is too much).

## 4. Getting Google Photos to show the new dates

- **Files not yet uploaded:** nothing to do — Photos reads the fixed dates
  at upload time and shows them correctly.
- **Files already uploaded:** Google Photos stores the metadata it saw at
  upload. Fixing the local file does not rewrite what is already on the
  server, so **re-upload the fixed files** (or remove and re-add them in
  Photos) to refresh their dates.
- Give Photos a little time after uploading; new items can take minutes to
  appear with correct dates.
- To double-check a file without opening Photos, select it in MD Studio's
  File Explorer and read the **Metadata Preview** under the list: the
  embedded dates should now equal the filesystem date (no yellow mismatch
  rows).

## 5. Things that look like problems but are not

- **`MediaCreateDate not writable in PNG`** — informational. PNG and JPEG
  have no field for this video-style tag; nothing is broken. The dates
  Photos uses are still written and verified.
- **`MediaCreateDate` greyed out in the Metadata Editor** — same reason:
  the selected file's format cannot store it, so the box is disabled.
- **A batch that skips every file** — those files already match; the fix
  was applied by an earlier run.
- **Dates one hour off** — some files embed a timezone offset (for example
  `+02:00`). MD Studio copies the filesystem time as-is, matching how the
  original exiftool command behaved; Photos converts using the offset.

## 6. Quick reference

| You want | Where |
|---|---|
| See which files have wrong dates | File Explorer → select file → Metadata Preview |
| Fix one file carefully | Metadata Editor → Validate / Dry run |
| Fix many files | Monitor → FileModifyDate + all four boxes → Start batch |
| Undo one file | Rename its `.bak` over the edited file |
| See what happened | History → Export report |
| Turn backups off (save disk space) | Settings → Batch Processing |