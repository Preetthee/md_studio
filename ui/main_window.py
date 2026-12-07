import customtkinter as ctk

from tkinter import filedialog

from core.exiftool import ExifTool


class MainWindow(ctk.CTk):

    def __int__(self):
        super().__init__()

        self.title("MD Studio")
        self.geometry("1100x700")
        self.resizable(False,False)
        self.minsize(850,550)

        ctk.set_appearance_mode("system")
        ctk.set_default_color_theme("blue")

        self.exiftool = ExifTool()

        self.selected_folder = None

        self.build_ui()
        self.check_exiftool()

    def build_ui(self):

        #header
        self.header = ctk.CTkFrame(self)
        self.header.pack(fill="x", padx=20, pady=15)

        self.title_label = ctk.CTkLabel(
            self.header,
            text="Checking ExifTool...",
            text_color="orange"
        )

        self.status_label.pack(side="right", padx = 15)

        self.content = ctk.CTkFrame(self)
        self.content.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=(0,20),
            )

        self.folder_button = ctk.CTkButton(
            self.content,
            text="select Folder",
            command=self.selected_folder
        )

        self.folder_button.pack(pady=20)

        self.welcome_label = ctk.CTkLabel(
            self.content,
            text="Welcome to MD Studio",
            font=("Arial", 22, "bold")
        )

        self.welcome_label.pack(pady=30)

    def checl_exfiltool(self):

        if self.exiftool.is_available():

            version = self.exiftool.get_version()

            self.status_label.configure(
                text=f"ExifTool connected | Version {version}",
                text_color="#4ade80"
            )
        else:
            self.status_label.configure(
                            text=f"ExifTool not found",
                            text_color="#f87171"
                        )

    def select_folder(self):
        folder = filedialog.askdirectory(
            title="Select media folder"
        )

        if folder:
            self.selected_folder = folder

            self.folder_label.configure(
                text=folder
            )
