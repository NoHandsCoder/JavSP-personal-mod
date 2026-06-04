"""DMM/FANZA cover and plot crawler."""
import json
import logging
import os
import re
import sys
from html import unescape


sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from core.config import cfg
from core.datatype import MovieInfo
from web.base import get_resp_text, request_get, resp2html
from web.exceptions import MovieNotFoundError


logger = logging.getLogger(__name__)
DMM_COOKIES = {
    'age_check_done': '1',
    'ckcy': '1',
    'cklg': 'ja',
}

DMM_PAGE_CHROME_MARKERS = (
    'JavaScriptの設定方法',
    '安心な梱包',
    'お気に入り',
    'レビューを見る',
    '全てのレビュー',
    '違反を報告',
    '不適切なレビュー',
    '注文方法',
    '出品しています',
    'DVDコレクター',
    '前の画像へ',
    '次の画像へ',
    '送料無料',
    '順次発送',
    '発送',
    'キャンセル',
    '報告する',
)

DMM_LABEL_PREFIXES = {
    # Prestige titles such as ABW-296 use DMM cid 118abw296.
    'abw': ('118',),
}


def _content_id_candidates(dvdid):
    match = re.match(r'^([A-Z]+)[-_]?0*(\d+)([A-Z]*)$', dvdid.upper())
    if not match:
        return []

    label, number, suffix = match.groups()
    label = label.lower()
    suffix = suffix.lower()

    candidates = []
    for num in (number.zfill(5), number.zfill(3), number):
        candidates.append(f'{label}{num}{suffix}')
    for num in (number.zfill(5), number.zfill(3), number):
        candidates.append(f'1{label}{num}{suffix}')
    for prefix in DMM_LABEL_PREFIXES.get(label, ()):
        for num in (number.zfill(5), number.zfill(3), number):
            candidates.append(f'{prefix}{label}{num}{suffix}')

    clean = []
    for cid in candidates:
        if cid not in clean:
            clean.append(cid)
    return clean


def _image_urls(cid):
    return (
        f'https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/{cid}/{cid}pl.jpg?f=webp',
        f'https://pics.dmm.co.jp/mono/movie/adult/{cid}/{cid}pl.jpg',
    )


def _detail_urls(cid):
    return (
        f'https://www.dmm.co.jp/digital/videoa/-/detail/=/cid={cid}/',
        f'https://www.dmm.co.jp/mono/dvd/-/detail/=/cid={cid}/',
        f'https://video.dmm.co.jp/av/content/?id={cid}',
    )


def _looks_like_page_chrome(text):
    text = str(text or '')
    marker_count = sum(1 for marker in DMM_PAGE_CHROME_MARKERS if marker in text)
    return marker_count >= 2 or ('レビュー' in text and '違反を報告' in text)


def _clean_plot(text, allow_meta=False):
    if not text:
        return None
    text = unescape(str(text))
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip(' \t\r\n-|')
    if len(text) < 20:
        return None
    if _looks_like_page_chrome(text):
        return None
    if len(text) > 1800 and any(word in text for word in ('レビュー', '発送', '注文', '報告')):
        return None
    if text.endswith('...'):
        return None

    boilerplate_words = ('FANZA', 'DMM', '通販', '動画', 'サンプル', 'レビュー')
    if (not allow_meta) and any(word in text for word in boilerplate_words) and len(text) < 120:
        return None
    if text.startswith(('http://', 'https://')):
        return None
    return text


def _better_plot(current, candidate):
    if not candidate:
        return current
    if not current:
        return candidate
    if len(candidate) > len(current):
        return candidate
    return current


def _clean_title(text):
    if not text:
        return None
    text = unescape(str(text))
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip(' \t\r\n-|')
    text = re.sub(r'\s*[-|｜]\s*(FANZA|DMM).*$', '', text, flags=re.I).strip()
    if not text or len(text) < 3:
        return None
    if text.startswith(('http://', 'https://')):
        return None
    return text


def _clean_serial(text):
    if not text:
        return None
    text = unescape(str(text))
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip(' \t\r\n-|')
    text = re.sub(r'^(シリーズ|シリーズ名)\s*[:：]?\s*', '', text)
    if not text or len(text) < 2:
        return None
    if len(text) > 80 or '#' in text or _looks_like_page_chrome(text):
        return None
    if text.startswith(('http://', 'https://')):
        return None
    return text


def _json_string(text):
    try:
        return json.loads('"' + text + '"')
    except Exception:
        return text.replace('\\/', '/')


def _walk_json(obj):
    keys = {'description', 'comment', 'summary', 'story', 'overview', 'introduction'}
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in keys and isinstance(value, str):
                yield value
            else:
                yield from _walk_json(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_json(item)


def _walk_json_by_keys(obj, keys):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in keys and isinstance(value, str):
                yield value
            else:
                yield from _walk_json_by_keys(value, keys)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_json_by_keys(item, keys)


def _extract_title(html, raw_text):
    candidates = []

    for node in html.xpath("//script[@type='application/ld+json']/text()"):
        try:
            data = json.loads(node)
        except Exception:
            continue
        if isinstance(data, dict):
            for key in ('name', 'headline'):
                value = data.get(key)
                if isinstance(value, str):
                    candidates.append(value)

    xpath_candidates = [
        "//h1//text()",
        "//*[contains(@class, 'title')]//h1//text()",
        "//*[contains(@class, 'productTitle')]//text()",
        "//meta[@property='og:title']/@content",
        "//title/text()",
    ]
    for xpath in xpath_candidates:
        text = ' '.join(i.strip() for i in html.xpath(xpath) if i.strip())
        if text:
            candidates.append(text)

    for pattern in (
        r'"(?:name|headline|title)"\s*:\s*"((?:\\.|[^"\\])*)"',
        r'&quot;(?:name|headline|title)&quot;\s*:\s*&quot;(.+?)&quot;',
    ):
        for match in re.findall(pattern, raw_text, flags=re.I | re.S):
            candidates.append(_json_string(match))

    for text in candidates:
        title = _clean_title(text)
        if title:
            return title


def _extract_serial(html, raw_text):
    candidates = []

    for node in html.xpath("//script[@type='application/ld+json']/text()"):
        try:
            data = json.loads(node)
        except Exception:
            continue
        candidates.extend(_walk_json_by_keys(data, {'series', 'seriesname'}))

    label_xpaths = [
        "//*[self::td or self::th or self::dt][normalize-space(.)='シリーズ' or normalize-space(.)='シリーズ：' or normalize-space(.)='シリーズ名']/following-sibling::*[1]//a/text()",
        "//*[self::td or self::th or self::dt][normalize-space(.)='シリーズ' or normalize-space(.)='シリーズ：' or normalize-space(.)='シリーズ名']/following-sibling::*[1]//text()",
        "//span[normalize-space(.)='シリーズ' or normalize-space(.)='シリーズ：' or normalize-space(.)='シリーズ名']/following-sibling::a[1]/text()",
    ]
    for xpath in label_xpaths:
        text = ' '.join(i.strip() for i in html.xpath(xpath) if i.strip())
        if text:
            candidates.append(text)

    for pattern in (
        r'"(?:series|seriesName)"\s*:\s*"((?:\\.|[^"\\])*)"',
        r'&quot;(?:series|seriesName)&quot;\s*:\s*&quot;(.+?)&quot;',
    ):
        for match in re.findall(pattern, raw_text, flags=re.I):
            candidates.append(_json_string(match))

    for text in candidates:
        serial = _clean_serial(text)
        if serial:
            return serial


def _extract_plot(html, raw_text):
    candidates = []

    for node in html.xpath("//script[@type='application/ld+json']/text()"):
        try:
            data = json.loads(node)
        except Exception:
            continue
        candidates.extend(_walk_json(data))

    direct_node_xpaths = [
        "//div[contains(concat(' ', normalize-space(@class), ' '), ' mg-b20 ') and contains(concat(' ', normalize-space(@class), ' '), ' lh4 ')]/p[contains(concat(' ', normalize-space(@class), ' '), ' mg-b20 ')]",
        "//td/div[contains(concat(' ', normalize-space(@class), ' '), ' mg-b20 ') and contains(concat(' ', normalize-space(@class), ' '), ' lh4 ')]/p",
    ]
    best_direct_plot = None
    for xpath in direct_node_xpaths:
        for node in html.xpath(xpath):
            text = ' '.join(i.strip() for i in node.xpath(".//text()") if i.strip())
            plot = _clean_plot(text)
            if plot:
                best_direct_plot = _better_plot(best_direct_plot, plot)
        if best_direct_plot:
            return best_direct_plot

    direct_xpaths = [
        "//div[contains(concat(' ', normalize-space(@class), ' '), ' mg-b20 ') and contains(concat(' ', normalize-space(@class), ' '), ' lh4 ')]/p[contains(concat(' ', normalize-space(@class), ' '), ' mg-b20 ')]//text()",
        "//td/div[contains(concat(' ', normalize-space(@class), ' '), ' mg-b20 ') and contains(concat(' ', normalize-space(@class), ' '), ' lh4 ')]/p//text()",
    ]
    for xpath in direct_xpaths:
        text = ' '.join(i.strip() for i in html.xpath(xpath) if i.strip())
        plot = _clean_plot(text)
        if plot:
            return plot

    label_xpaths = [
        "//*[contains(normalize-space(.), '商品紹介')]/following::*[self::p or self::div][1]//text()",
        "//*[contains(normalize-space(.), '商品説明')]/following::*[self::p or self::div or self::td][1]//text()",
        "//*[contains(normalize-space(.), '商品コメント')]/following::*[self::p or self::div or self::td][1]//text()",
        "//*[contains(normalize-space(.), '作品紹介')]/following::*[self::p or self::div][1]//text()",
        "//*[contains(normalize-space(.), '内容紹介')]/following::*[self::p or self::div][1]//text()",
        "//*[contains(normalize-space(.), '内容説明')]/following::*[self::p or self::div or self::td][1]//text()",
        "//*[contains(normalize-space(.), '解説')]/following::*[self::p or self::div or self::td][1]//text()",
        "//*[contains(normalize-space(.), 'あらすじ')]/following::*[self::p or self::div or self::td][1]//text()",
        "//*[contains(normalize-space(.), 'ストーリー')]/following::*[self::p or self::div][1]//text()",
        "//tr[.//*[contains(normalize-space(.), '商品説明') or contains(normalize-space(.), '商品コメント') or contains(normalize-space(.), '内容説明')]]/td[last()]//text()",
        "//dl[.//*[contains(normalize-space(.), '商品説明') or contains(normalize-space(.), '商品コメント') or contains(normalize-space(.), '内容説明')]]/dd[1]//text()",
    ]
    for xpath in label_xpaths:
        text = ' '.join(i.strip() for i in html.xpath(xpath) if i.strip())
        if text:
            candidates.append(text)

    class_xpath = (
        "//*[contains(@class, 'description') or contains(@class, 'summary') or "
        "contains(@class, 'comment') or contains(@class, 'introduction')]//text()"
    )
    class_text = ' '.join(i.strip() for i in html.xpath(class_xpath) if i.strip())
    if class_text:
        candidates.append(class_text)

    for pattern in (
        r'(?:商品説明|商品コメント|内容説明|作品紹介|商品紹介|ストーリー|あらすじ)</[^>]+>\s*<[^>]+>((?:(?!</t[dh]>|</div>|</dd>).){20,3000})',
        r'"(?:description|comment|summary|story|overview|introduction)"\s*:\s*"((?:\\.|[^"\\])*)"',
        r'&quot;(?:description|comment|summary|story|overview|introduction)&quot;\s*:\s*&quot;(.+?)&quot;',
    ):
        for match in re.findall(pattern, raw_text, flags=re.I):
            candidates.append(_json_string(match))

    best_plot = None
    for text in candidates:
        plot = _clean_plot(text)
        if plot:
            best_plot = _better_plot(best_plot, plot)
    if best_plot:
        return best_plot

    for text in html.xpath("//meta[@property='og:description']/@content | //meta[@name='description']/@content"):
        plot = _clean_plot(text, allow_meta=True)
        if plot and not any(word in plot for word in ('FANZA', 'DMM.com')):
            best_plot = _better_plot(best_plot, plot)
    return best_plot


def _fetch_detail(candidates):
    # Try every normalized CID form. Some DMM mono pages use non-padded IDs
    # such as "1stars637" even when the cover uses "1stars00637".
    plot_cids = []
    for cid in candidates:
        if cid not in plot_cids:
            plot_cids.append(cid)

    timeout = getattr(cfg.Network, 'timeout', 10)
    found_title = None
    found_plot = None
    found_serial = None
    for cid in plot_cids:
        for url in _detail_urls(cid):
            try:
                resp = request_get(url, cookies=DMM_COOKIES, timeout=timeout, delay_raise=True)
                if resp.status_code != 200:
                    continue
                html = resp2html(resp)
                raw_text = get_resp_text(resp)
                title = _extract_title(html, raw_text)
                serial = _extract_serial(html, raw_text)
                plot = _extract_plot(html, raw_text)
                found_title = found_title or title
                found_plot = _better_plot(found_plot, plot)
                found_serial = found_serial or serial
                if title or plot or serial:
                    logger.debug(
                        f"DMM detail matched cid={cid}: "
                        f"title={bool(title)}, plot={len(plot or '')}, serial={bool(serial)}"
                    )
                if found_title and found_plot and found_serial:
                    return found_title, found_plot, found_serial
            except Exception as e:
                logger.debug(f"DMM: failed to fetch detail from '{url}': {e}", exc_info=True)
    return found_title, found_plot, found_serial


def parse_data(movie: MovieInfo):
    """Provide DMM/FANZA fanart candidates, title, plot, and series if available."""
    if not movie.dvdid or movie.dvdid.upper().startswith('FC2'):
        raise MovieNotFoundError(__name__, movie.dvdid or movie.cid)

    candidates = _content_id_candidates(movie.dvdid)
    if not candidates:
        raise MovieNotFoundError(__name__, movie.dvdid)

    covers = []
    for cid in candidates:
        covers.extend(_image_urls(cid))
    movie.cover = covers[0]
    movie.cover_candidates = covers
    movie.title, movie.plot, movie.serial = _fetch_detail(candidates)
