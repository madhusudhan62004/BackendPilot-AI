import shutil
from pathlib import Path
from zipfile import BadZipFile, ZipFile

# Entries that ZIP tools add around the real repository content.
IGNORED_ROOT_ENTRIES = {"__MACOSX", ".DS_Store"}


class InvalidRepositoryArchive(Exception):
    """Raised when an uploaded ZIP is corrupt or contains unsafe paths."""


def extract_repository(zip_path: str, extract_path: str) -> Path:
    zip_file = Path(zip_path)
    destination = Path(extract_path)

    destination.mkdir(parents=True, exist_ok=True)

    try:
        with ZipFile(zip_file, "r") as archive:
            for member in archive.infolist():
                member_path = destination / member.filename

                if not member_path.resolve().is_relative_to(destination.resolve()):
                    raise InvalidRepositoryArchive(
                        "ZIP contains an unsafe file path"
                    )

                if member.is_dir():
                    member_path.mkdir(parents=True, exist_ok=True)
                else:
                    member_path.parent.mkdir(parents=True, exist_ok=True)

                    with archive.open(member) as source:
                        with open(member_path, "wb") as target:
                            # Stream to disk instead of loading the file into memory
                            shutil.copyfileobj(source, target)
    except BadZipFile as exc:
        raise InvalidRepositoryArchive(
            "Uploaded file is not a valid ZIP archive"
        ) from exc

    return destination


def resolve_repository_root(extracted_path: str) -> Path:
    """
    Return the directory that actually contains the repository's code.

    ZIPs usually wrap everything in one top-level folder
    (my-project.zip -> my-project/app/...). The analyzers expect the
    folder that contains `app/`, so descend through such wrapper folders.
    """
    root = Path(extracted_path)

    while True:
        entries = [
            entry
            for entry in root.iterdir()
            if entry.name not in IGNORED_ROOT_ENTRIES
        ]

        if (
            len(entries) == 1
            and entries[0].is_dir()
            and entries[0].name != "app"                # the code package itself
            and not (entries[0] / "__init__.py").exists()  # not a Python package
        ):
            root = entries[0]
        else:
            return root