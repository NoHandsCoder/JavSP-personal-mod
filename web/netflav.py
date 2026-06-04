"""从 Netflav 抓取高清封面"""
import json
import os
import re
import sys
import logging
from urllib.parse import quote, urljoin


sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from web.base import Request, resp2html
from web.exceptions import *
from core.config import cfg
from core.datatype import MovieInfo


logger = logging.getLogger(__name__)
request = Request(use_scraper=True)
request.headers.update({
    'Accept-Language': 'zh-CN,zh;q=0.9,zh-TW;q=0.8,en-US;q=0.7,en;q=0.6,ja;q=0.5',
    'Referer': 'https://netflav.com/',
})

fallback_urls = [
    'https://netflav5.com/',
    'https://netflav.com/',
    'https://netflav.site/',
    'https://netflav.fans/',
]


def _candidate_base_urls():
    urls = []
    configured = getattr(cfg.ProxyFree, 'netflav', '')
    if configured:
        urls.append(configured)
    urls.extend(fallback_urls)

    clean = []
    for url in urls:
        url = url.strip().rstrip('/') + '/'
        if url not in clean:
            clean.append(url)
    return clean


def _get_html(url):
    resp = request.get(url, delay_raise=True)
    if resp.status_code == 404:
        raise MovieNotFoundError(__name__, url)
    if resp.status_code in (403, 503):
        raise SiteBlocked(f'Netflav: {resp.status_code} 禁止访问: {url}')
    if resp.status_code != 200:
        raise WebsiteError(f'Netflav: {resp.status_code} 非预期状态码: {url}')
    return resp2html(resp)


def _norm_id(value):
    return re.sub(r'[^A-Z0-9]', '', value.upper())


def _id_aliases(dvdid):
    normalized = _norm_id(dvdid)
    aliases = [normalized]
    match = re.match(r'^([A-Z]+)0*(\d+)([A-Z]*)$', normalized)
    if match:
        label, number, suffix = match.groups()
        number = str(int(number))
        for num in (number, number.zfill(3), number.zfill(5)):
            aliases.append(f'{label}{num}{suffix}')

    clean = []
    for alias in aliases:
        if alias and alias not in clean:
            clean.append(alias)
    return clean


def _match_id(value, dvdid):
    haystack = _norm_id(value)
    return any(alias in haystack for alias in _id_aliases(dvdid))


def _abs_url(url, base_url):
    if not url:
        return None
    url = url.strip()
    if url.startswith('//'):
        return 'https:' + url
    return urljoin(base_url, url)


def _upgrade_cover_url(url):
    """尽量把 DMM 小封面升级成大封面。"""
    if not url:
        return url
    # DMM: .../snos00239ps.jpg -> .../snos00239pl.jpg
    url = re.sub(r'ps(\.[a-zA-Z0-9]+)(?:\?.*)?$', r'pl\1', url)
    # 部分镜像会把尺寸写进路径或文件名，保守地只处理常见封面后缀。
    url = url.replace('/small/', '/large/')
    return url


def _meta_content(html, *names):
    values = []
    for name in names:
        values.extend(html.xpath(f"//meta[@property='{name}']/@content"))
        values.extend(html.xpath(f"//meta[@name='{name}']/@content"))
    return [i.strip() for i in values if i and i.strip()]


def _extract_json_images(html):
    images = []
    for text in html.xpath("//script[@type='application/ld+json']/text()"):
        try:
            data = json.loads(text)
        except Exception:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                image = item.get('image') or item.get('thumbnailUrl')
                if isinstance(image, str):
                    images.append(image)
                elif isinstance(image, list):
                    images.extend([i for i in image if isinstance(i, str)])
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return images


def _extract_cover_urls(html, base_url, dvdid):
    urls = []
    urls.extend(_meta_content(html, 'og:image', 'twitter:image', 'thumbnail'))
    urls.extend(html.xpath("//link[@rel='image_src']/@href"))
    urls.extend(_extract_json_images(html))

    for attr in ('src', 'data-src', 'data-original', 'data-lazy-src'):
        urls.extend(html.xpath(f"//img/@{attr}"))

    id_aliases = _id_aliases(dvdid)
    cleaned = []
    matched = []
    for url in urls:
        url = _abs_url(url, base_url)
        if not url:
            continue
        if not re.search(r'\.(jpg|jpeg|png|webp)(\?|$)', url, re.I):
            continue
        low = url.lower()
        if any(skip in low for skip in ('logo', 'avatar', 'icon', 'banner', 'sprite')):
            continue
        url = _upgrade_cover_url(url)
        if url not in cleaned:
            cleaned.append(url)
        if any(alias in _norm_id(url) for alias in id_aliases) and url not in matched:
            matched.append(url)

    # Netflav is only a cover source. If the image URL cannot be tied back to
    # the requested id, skip it instead of risking a nearby search result.
    cleaned = matched

    def score(url):
        low = url.lower()
        value = 0
        norm_url = _norm_id(url)
        if any(alias in norm_url for alias in id_aliases):
            value += 50
        if any(i in low for i in ('og:image', 'cover', 'poster', 'package', 'pl.jpg')):
            value += 30
        if 'dmm.co.jp' in low or 'awsimgsrc' in low or '7mmtv' in low:
            value += 20
        if any(i in low for i in ('preview', 'sample', 'thumb', 'thumbnail', 'ps.jpg')):
            value -= 10
        return value

    return sorted(cleaned, key=score, reverse=True)


def _find_detail_url(search_html, base_url, dvdid):
    links = search_html.xpath("//a[contains(@href, '/video?id=')]")
    for link in links:
        href = link.get('href')
        text = ' '.join(i.strip() for i in link.xpath(".//text()") if i.strip())
        imgs = ' '.join(link.xpath(".//img/@alt | .//img/@title | .//img/@src"))
        if _match_id(' '.join([href or '', text, imgs]), dvdid):
            return _abs_url(href, base_url)
    return None


def _page_matches_id(html, dvdid):
    values = []
    values.extend(html.xpath("//title/text()"))
    values.extend(html.xpath("//h1//text() | //h2//text() | //h3//text()"))
    values.extend(html.xpath("//meta/@content"))
    values.extend(html.xpath("//img/@alt | //img/@title | //img/@src"))
    values.extend(html.xpath("//a[contains(@href, '/video?id=')]/@href"))
    return _match_id(' '.join(i.strip() for i in values if i and i.strip()), dvdid)


def parse_data(movie: MovieInfo):
    dvdid = movie.dvdid
    last_error = None
    for base_url in _candidate_base_urls():
        try:
            search_url = urljoin(base_url, f"search?keyword={quote(dvdid)}")
            search_html = _get_html(search_url)
            detail_url = _find_detail_url(search_html, base_url, dvdid)
            if not detail_url:
                if search_html.xpath("//a[contains(@href, '/video?id=')]") or not _page_matches_id(search_html, dvdid):
                    raise MovieNotFoundError(__name__, dvdid)
                # 有些站点会直接把搜索结果渲染成详情内容。
                detail_html = search_html
                detail_url = search_url
            else:
                detail_html = _get_html(detail_url)
                if not _page_matches_id(detail_html, dvdid):
                    raise MovieNotFoundError(__name__, dvdid)

            covers = _extract_cover_urls(detail_html, base_url, dvdid)
            if not covers:
                raise MovieNotFoundError(__name__, dvdid)

            # Netflav 只作为高清封面源使用；不要写入标题、演员、日期等 NFO 字段。
            movie.cover = covers[0]
            movie.big_cover = covers[0]
            return
        except CrawlerError as e:
            last_error = e
            logger.debug(e, exc_info=True)
        except Exception as e:
            last_error = e
            logger.debug(f'Netflav 抓取失败: {base_url}: {e}', exc_info=True)

    if last_error:
        logger.debug(f'Netflav 未能取得封面，已交给后续图源: {dvdid}: {last_error}')
    raise MovieNotFoundError(__name__, dvdid)
