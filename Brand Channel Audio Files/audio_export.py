import re
import zipfile
import tempfile
import requests

from pathlib import Path
from config import BRAND_MAPPING


BASE_URL = "https://wa.me.synapselive.com/images/"


def safe_name(value):

    value = str(value or "unknown")

    return re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        value
    )[:100]


def download_audio(record, folder):

    media_id = record.get("media_id")

    if not media_id:
        return None

    media_id = str(media_id)

    # Get brand name from Phone Number ID
    brand_name = BRAND_MAPPING.get(
        str(record["phone_number_id"]),
        "Unknown"
    )

    # Generate audio filename
    filename = (
        f"{safe_name(record['mobile_num'])}_"
        f"{safe_name(record.get('surveyid'))}_"
        f"{safe_name(brand_name)}.ogg"
    )

    url = f"{BASE_URL}{media_id}.ogg"

    destination = Path(folder) / filename

    response = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30
    )

    response.raise_for_status()

    # Maximum audio size: 25 MB
    if len(response.content) > 25 * 1024 * 1024:
        raise ValueError("Audio file exceeds 25 MB.")

    destination.write_bytes(response.content)

    return destination


def create_audio_zip(records, output_path, progress_callback=None):

    successful = 0
    failed = 0
    errors = []

    filename_counts = {}

    with tempfile.TemporaryDirectory() as temp_dir:

        with zipfile.ZipFile(
            output_path,
            "w",
            zipfile.ZIP_DEFLATED
        ) as archive:

            for index, record in enumerate(records, start=1):

                try:
                    file_path = download_audio(record, temp_dir)

                    if file_path:

                        original_name = file_path.stem
                        extension = file_path.suffix

                        count = filename_counts.get(
                            file_path.name, 0
                        )

                        filename_counts[file_path.name] = count + 1

                        if count > 0:
                            archive_name = (
                                f"{original_name}_{count + 1}"
                                f"{extension}"
                            )
                        else:
                            archive_name = file_path.name

                        archive.write(
                            file_path,
                            arcname=archive_name
                        )

                        file_path.unlink(missing_ok=True)
                        successful += 1

                except Exception as error:

                    failed += 1
                    errors.append(str(error))

                if progress_callback:
                    progress_callback(
                        index,
                        len(records),
                        successful,
                        failed
                    )

    return {
        "successful": successful,
        "failed": failed,
        "errors": errors,
        "zip_path": str(output_path)
    }