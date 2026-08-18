import os
import sys
import time
import re
from pathlib import Path

import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
from openai import OpenAI
from mutagen.mp4 import MP4
from mutagen.easyid3 import EasyID3


load_dotenv()

BASE_DIR = Path(__file__).parent
DOWNLOAD_DIR = BASE_DIR / "downloads"
TRANSCRIPT_DIR = BASE_DIR / "transcripts"

DOWNLOAD_DIR.mkdir(exist_ok=True)
TRANSCRIPT_DIR.mkdir(exist_ok=True)


# ============================================================
# 文件名清理
# ============================================================

def sanitize_filename(name: str):
    """
    删除 Windows 文件名中不能出现的字符。
    """

    name = re.sub(r'[<>:"/\\|?*]', " ", name)
    name = " ".join(name.split())

    # Windows 不喜欢文件名最后是句点或空格
    name = name.rstrip(". ")

    if not name:
        name = "podcast"

    # 防止文件名过长
    if len(name) > 180:
        name = name[:180].rstrip()

    return name


# ============================================================
# 从小宇宙页面获取标题 + 找到真实音频
# ============================================================

def find_episode_info(episode_url: str):

    print("\n[1/4] 正在打开小宇宙...")

    audio_urls = []
    episode_title = None

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=False
        )

        page = browser.new_page()

        # ----------------------------------------------------
        # 监听网络请求
        # ----------------------------------------------------

        def handle_request(request):

            url = request.url
            clean_url = url.lower().split("?")[0]

            # 这里只允许真正的音频文件
            if (
                clean_url.endswith(".m4a")
                or clean_url.endswith(".mp3")
            ):

                if url not in audio_urls:

                    audio_urls.append(url)

                    print("\n发现音频：")
                    print(url)

        page.on("request", handle_request)

        # ----------------------------------------------------
        # 打开页面
        # ----------------------------------------------------

        page.goto(
            episode_url,
            wait_until="domcontentloaded",
            timeout=60000
        )

        time.sleep(3)

        # ----------------------------------------------------
        # 获取节目标题
        # ----------------------------------------------------

        try:

            og_title = page.locator(
                'meta[property="og:title"]'
            ).get_attribute("content")

            if og_title:
                episode_title = og_title.strip()

        except Exception:
            pass

        # og:title 没有的话使用网页 title
        if not episode_title:

            try:
                episode_title = page.title().strip()

            except Exception:
                episode_title = "podcast"

        # 某些网页 title 可能带“小宇宙”
        episode_title = re.sub(
            r"\s*[-|_]\s*小宇宙.*$",
            "",
            episode_title
        ).strip()

        print("\n节目标题：")
        print(episode_title)

        # ----------------------------------------------------
        # 尝试自动播放
        # ----------------------------------------------------

        selectors = [
            "button",
            "[role='button']"
        ]

        clicked = False

        for selector in selectors:

            try:

                elements = page.locator(
                    selector
                ).all()

                for element in elements:

                    try:
                        text = element.inner_text()
                    except Exception:
                        text = ""

                    aria = (
                        element.get_attribute(
                            "aria-label"
                        )
                        or ""
                    )

                    combined = (
                        text + " " + aria
                    ).lower()

                    if (
                        "播放" in combined
                        or "play" in combined
                    ):

                        try:

                            element.click()

                            print(
                                "\n已尝试自动播放。"
                            )

                            clicked = True
                            break

                        except Exception:
                            pass

                if clicked:
                    break

            except Exception:
                pass

        # ----------------------------------------------------
        # 等待音频请求
        # ----------------------------------------------------

        for _ in range(15):

            if audio_urls:
                break

            time.sleep(1)

        # 如果没找到，让用户手动点播放
        if not audio_urls:

            print(
                "\n暂时没有检测到音频。"
            )

            print(
                "请在打开的浏览器中手动点击一次播放。"
            )

            for _ in range(30):

                if audio_urls:
                    break

                time.sleep(1)

        browser.close()

    # --------------------------------------------------------
    # 检查结果
    # --------------------------------------------------------

    if not audio_urls:

        raise RuntimeError(
            "没有找到 m4a/mp3 音频请求。"
        )

    # 优先 m4a
    for url in audio_urls:

        clean_url = (
            url.lower().split("?")[0]
        )

        if clean_url.endswith(".m4a"):

            return (
                url,
                episode_title
            )

    # 其次 mp3
    for url in audio_urls:

        clean_url = (
            url.lower().split("?")[0]
        )

        if clean_url.endswith(".mp3"):

            return (
                url,
                episode_title
            )

    raise RuntimeError(
        "没有找到有效音频文件。"
    )


# ============================================================
# 下载音频
# ============================================================

def download_audio(
    audio_url: str,
    episode_title: str
):

    print("\n[2/4] 正在下载音频...")

    clean_url = (
        audio_url.lower().split("?")[0]
    )

    if clean_url.endswith(".mp3"):
        extension = ".mp3"
    else:
        extension = ".m4a"

    safe_title = sanitize_filename(
        episode_title
    )

    filename = (
        safe_title + extension
    )

    output_path = (
        DOWNLOAD_DIR / filename
    )

    headers = {

        "User-Agent": (
            "Mozilla/5.0 "
            "(Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 "
            "(KHTML, like Gecko) "
            "Chrome/140 Safari/537.36"
        ),

        "Referer":
            "https://www.xiaoyuzhoufm.com/"
    }

    with requests.get(
        audio_url,
        headers=headers,
        stream=True,
        timeout=120
    ) as response:

        response.raise_for_status()

        total = int(
            response.headers.get(
                "content-length",
                0
            )
        )

        downloaded = 0

        with open(
            output_path,
            "wb"
        ) as file:

            for chunk in response.iter_content(
                chunk_size=1024 * 1024
            ):

                if not chunk:
                    continue

                file.write(chunk)

                downloaded += len(chunk)

                if total:

                    percent = (
                        downloaded
                        / total
                        * 100
                    )

                    print(
                        f"\r下载进度："
                        f"{percent:.1f}%",
                        end=""
                    )

    print(
        f"\n\n下载完成：\n"
        f"{output_path}"
    )

    return output_path


# ============================================================
# 修改音频内部 Metadata
# ============================================================

def write_metadata(
    audio_path: Path,
    episode_title: str
):

    print(
        "\n[3/4] 正在整理音频 Metadata..."
    )

    try:

        extension = (
            audio_path.suffix.lower()
        )

        # ----------------------------------------------------
        # M4A
        # ----------------------------------------------------

        if extension == ".m4a":

            audio = MP4(
                str(audio_path)
            )

            # Apple/M4A title tag
            audio["\xa9nam"] = [
                episode_title
            ]

            audio.save()

        # ----------------------------------------------------
        # MP3
        # ----------------------------------------------------

        elif extension == ".mp3":

            try:

                audio = EasyID3(
                    str(audio_path)
                )

            except Exception:

                from mutagen.mp3 import MP3

                audio_file = MP3(
                    str(audio_path)
                )

                audio_file.add_tags()

                audio_file.save()

                audio = EasyID3(
                    str(audio_path)
                )

            audio["title"] = [
                episode_title
            ]

            audio.save()

        print(
            "Metadata 已更新。"
        )

    except Exception as e:

        print(
            "Metadata 修改失败，"
            "但不影响音频使用："
        )

        print(e)


# ============================================================
# OpenAI 转录
# ============================================================

def transcribe(
    audio_path: Path
):

    print(
        "\n[4/4] 正在准备转录..."
    )

    api_key = os.getenv(
        "OPENAI_API_KEY"
    )

    if not api_key:

        print(
            "\n没有找到 OPENAI_API_KEY。"
        )

        print(
            "音频下载和整理已经完成，"
            "暂时跳过自动转录。"
        )

        return None

    client = OpenAI(
        api_key=api_key
    )

    print(
        "正在发送音频进行转录..."
    )

    with open(
        audio_path,
        "rb"
    ) as audio_file:

        result = (
            client.audio.transcriptions.create(
                model="gpt-4o-transcribe",
                file=audio_file,
                language="zh"
            )
        )

    text = result.text

    output_path = (
        TRANSCRIPT_DIR
        / f"{audio_path.stem}.txt"
    )

    output_path.write_text(
        text,
        encoding="utf-8"
    )

    print(
        f"\n转录完成：\n"
        f"{output_path}"
    )

    return output_path


# ============================================================
# MAIN
# ============================================================

def main():

    print(
        "\n"
        "====================================\n"
        "       小宇宙 Podcast 自动处理\n"
        "===================================="
    )

    if len(sys.argv) >= 2:

        episode_url = (
            sys.argv[1]
        )

    else:

        episode_url = input(
            "\n粘贴小宇宙链接："
        ).strip()

    if (
        "xiaoyuzhoufm.com/episode/"
        not in episode_url
    ):

        print(
            "\n这看起来不是有效的"
            "小宇宙 Episode 链接。"
        )

        sys.exit(1)

    try:

        # 1. 获取信息
        (
            audio_url,
            episode_title
        ) = find_episode_info(
            episode_url
        )

        print(
            "\n============================"
        )

        print(
            f"节目：{episode_title}"
        )

        print(
            f"音频：{audio_url}"
        )

        print(
            "============================"
        )

        # 2. 下载
        audio_path = download_audio(
            audio_url,
            episode_title
        )

        # 3. Metadata
        write_metadata(
            audio_path,
            episode_title
        )

        # 4. Transcript
        transcript_path = transcribe(
            audio_path
        )

        # 最终结果
        print(
            "\n"
            "===================================="
        )

        print(
            "全部完成！"
        )

        print(
            f"\n节目："
            f"{episode_title}"
        )

        print(
            f"\n音频："
            f"{audio_path}"
        )

        if transcript_path:

            print(
                f"\nTranscript："
                f"{transcript_path}"
            )

        print(
            "\n"
            "===================================="
        )

    except Exception as e:

        print(
            "\n运行失败："
        )

        print(e)


if __name__ == "__main__":
    main()