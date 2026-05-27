import requests
from pathlib import Path
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import argparse 

ALLOWED_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp"]

def get_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("url", help="Type the url of the website you want images from")
    parser.add_argument("-o", "--output", default="download_image", help="The folder you want the images downloaded to")
    return parser.parse_args()


def get_soup(url):
    r = requests.get(url)
    r.raise_for_status()
    html = r.text
    soup = BeautifulSoup(r.text,"html.parser")
    return soup

def get_image_urls(soup, base_url):
    img_urls = []

    for img in soup.find_all("img"):
        src = img.get("src")

        if src:
            image_url = urljoin(base_url, src)
            img_urls.append(image_url)

    return img_urls

def get_unique_path(folder, filename):
    file_path = folder / filename

    if not file_path.exists():
        return file_path

stem = Path(filename).stem
suffix = Path(filename).suffix

counter = 1

while True:
    new_filename = f"{stem}_{counter}{suffix}"
    new_path = folder / new_filename

    if not new_path.exists():
        return new_path

    counter += 1

def get_filename(image_url):
    parsed_url = urlparse(image_url)
    return Path(parsed_url.path).name

def is_allowed_file(filename):
    extension = Path(filename).suffix.lower()
    return extension in ALLOWED_EXTENSIONS

#Creating an image folder
def download_image(image_url, folder):
    filename = get_filename(image_url)
    
    if not filename:
        return

    if not is_allowed_file(filename):
        print("Skipping:", image_url)
        return

    response = requests.get(image_url)
    response.raise_for_status()

    file_path = get_unique_path(folder, filename)
    file_path.write_bytes(response.content)

    print("Saved:", file_path)

def main():
    args = get_args()

    folder = Path(args.output)
    folder.mkdir(exist_ok=True)

    soup = get_soup(args.url)
    img_urls = get_image_urls(soup, args.url)

    for image_url in img_urls:
        download_image(image_url, folder)

if __name__ == "__main__":
    main()


