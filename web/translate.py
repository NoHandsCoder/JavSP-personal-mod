"""网页翻译接口"""
# 由于翻译服务不走代理，而且需要自己的错误处理机制，因此不通过base.py来管理网络请求
import os
import sys
import time
import uuid
import random
import logging
import re
import requests
from hashlib import md5


__all__ = ['translate', 'translate_movie_info']


sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from core.config import cfg
from core.datatype import MovieInfo


logger = logging.getLogger(__name__)


def _log_text_preview(text, limit=1000):
    text = str(text or '').replace('\r', ' ').replace('\n', ' ')
    text = ' '.join(text.split())
    if len(text) > limit:
        return text[:limit] + f'...（共{len(text)}字）'
    return text


def _sanitize_secret(text):
    text = str(text or '')
    return re.sub(r'(sk-[A-Za-z0-9_-]{6})[A-Za-z0-9_-]+', r'\1***', text)


def _engine_display(engine):
    names = {
        'google': 'Google翻译',
        'baidu': '百度翻译',
        'bing': 'Bing翻译',
        'claude': 'Claude API',
        'groq': 'Groq API',
        'openai_compatible': 'OpenAI兼容中转站',
    }
    return names.get(engine, engine)


def _looks_like_refusal(text):
    """判断翻译结果是否像模型拒绝/政策说明，而不是实际译文。"""
    if not text:
        return False
    raw = str(text).strip()
    lowered = raw.lower()

    direct_markers = (
        "i'm sorry",
        "i am sorry",
        "i can't",
        "i cannot",
        "cannot comply",
        "can't assist",
        "cannot assist",
        "unable to assist",
        "unable to translate",
        "not able to translate",
        "申し訳ありません",
        "翻訳できません",
    )
    if any(marker in lowered for marker in direct_markers):
        return True

    policy_markers = (
        '政策',
        '内容规范',
        '安全准则',
        '安全政策',
        '合规',
        '违反',
        '違反',
        'content policy',
        'safety policy',
        'policy',
        'guidelines',
    )
    refusal_markers = (
        '抱歉',
        '对不起',
        '對不起',
        '无法',
        '無法',
        '不能',
        '不便',
        '拒绝',
        '拒絕',
        '未能',
        '不提供',
        '不支持',
        'sorry',
        'cannot',
        "can't",
        'unable',
    )
    action_markers = (
        '翻译',
        '翻譯',
        '处理',
        '處理',
        '生成',
        '提供',
        '协助',
        '協助',
        '请求',
        '請求',
        'translate',
        'translation',
        'assist',
        'comply',
    )

    has_policy = any(marker in lowered for marker in policy_markers)
    has_refusal = any(marker in lowered for marker in refusal_markers)
    has_action = any(marker in lowered for marker in action_markers)
    return (has_policy and (has_refusal or has_action)) or (has_refusal and has_action)


def _protect_actress_names(texts, actress):
    """Use ASCII placeholders so translators do not rewrite actress names."""
    if not texts or not actress:
        return texts, {}

    mapping = {}
    protected = texts
    names = sorted({i for i in actress if i and i in protected}, key=len, reverse=True)
    for index, name in enumerate(names):
        token = f'JAVSPACTOR{index}TOKEN'
        protected = protected.replace(name, token)
        mapping[token] = name
    return protected, mapping


def _restore_actress_names(texts, mapping):
    if not texts or not mapping:
        return texts
    restored = texts
    for token, name in mapping.items():
        restored = restored.replace(token, name)
        restored = restored.replace(token.lower(), name)
    return restored


def _restore_translate_result(rtn, mapping):
    if 'trans' in rtn:
        rtn['trans'] = _restore_actress_names(rtn['trans'], mapping)
    if 'orig_break' in rtn:
        rtn['orig_break'] = [_restore_actress_names(i, mapping) for i in rtn['orig_break']]
    if 'trans_break' in rtn:
        rtn['trans_break'] = [_restore_actress_names(i, mapping) for i in rtn['trans_break']]
    return rtn


def translate_movie_info(info: MovieInfo):
    """根据配置翻译影片信息"""
    errors = []
    if cfg.Translate.engine and cfg.Translate.engine != 'openai_compatible':
        logger.warning(
            f"已禁用非中转站翻译器: {_engine_display(cfg.Translate.engine)}；"
            "本版本只使用OpenAI兼容中转站，翻译已跳过"
        )
        return errors
    engine_name = _engine_display(cfg.Translate.engine)
    # 翻译标题
    if info.title and cfg.Translate.translate_title and info.ori_title is None:
        logger.info(f"标题翻译器: {engine_name}")
        logger.info(f"标题翻译原文: {_log_text_preview(info.title)}")
        result = translate(info.title, cfg.Translate.engine, [])
        if 'trans' in result:
            if _looks_like_refusal(result['trans']):
                error = '翻译标题被模型拒绝或返回政策说明，已保留原标题: ' + _log_text_preview(result['trans'])
                errors.append(error)
                logger.error(error)
                return errors
            info.ori_title = info.title
            info.title = result['trans']
            # 如果有的话，附加断句信息
            if 'orig_break' in result:
                setattr(info, 'ori_title_break', result['orig_break'])
            if 'trans_break' in result:
                setattr(info, 'title_break', result['trans_break'])
            logger.info('标题翻译结果: ' + _log_text_preview(info.title))
        else:
            error = '翻译标题时出错，已保留原标题: ' + result['error']
            errors.append(error)
            logger.error(error)
    # 翻译简介
    if info.plot and cfg.Translate.translate_plot:
        logger.info(f"简介翻译器: {engine_name}")
        logger.info(f"简介翻译原文: {_log_text_preview(info.plot)}")
        result = translate(info.plot, cfg.Translate.engine, [])
        if 'trans' in result:
            if _looks_like_refusal(result['trans']):
                error = '翻译简介被模型拒绝或返回政策说明，已保留原简介: ' + _log_text_preview(result['trans'])
                errors.append(error)
                logger.error(error)
                return errors
            # 只有翻译过plot的影片才可能需要ori_plot属性，因此在运行时动态添加，而不添加到类型定义里
            setattr(info, 'ori_plot', info.plot)
            info.plot = result['trans']
            logger.info('简介翻译结果: ' + _log_text_preview(info.plot))
        else:
            error = '翻译简介时出错，已保留原简介: ' + result['error']
            errors.append(error)
            logger.error(error)
    return errors


def translate(texts, engine='google', actress=[]):
    """
    翻译入口：对错误进行处理并且统一返回格式

    Returns:
        dict: 翻译正常: {'trans': '译文', 'orig_break':['原句1', ...], 'trans_break': ['译句1', ...]}
              仅在能判断分句时有breaks字段，子句末尾可能有换行符\n
              翻译出错: {'error': 'baidu: 54000: PARAM_FROM_TO_OR_Q_EMPTY'}
    """
    rtn = {}
    err_msg = ''
    protected_texts, actress_mapping = _protect_actress_names(texts, actress)
    if actress_mapping:
        logger.debug('翻译时保护演员名: ' + ','.join(actress_mapping.values()))
    if engine == 'baidu':
        result = baidu_translate(protected_texts)
        if 'error_code' not in result:
            # 百度翻译的结果中的组表示的是按换行符分隔的不同段落，而不是句子
            paragraphs = [i['dst'] for i in result['trans_result']]
            rtn = {'trans': '\n'.join(paragraphs)}
        else:
            err_msg = "{}: {}: {}".format(engine, result['error_code'], result['error_msg'])
    elif engine == 'bing':
        # 使用动态词典保护原文中的女优名，防止翻译后认不出来
        for i in actress:
            texts = texts.replace(i, f'<mstrans:dictionary translation="{i}">{i}</mstrans:dictionary>')
        result = bing_translate(texts)
        if 'error' not in result:
            sentLen = result[0]['translations'][0]['sentLen']
            orig_break, trans_break = [], []
            # 对原文进行断句
            remaining = texts
            for i in sentLen['srcSentLen']:
                orig_break.append(remaining[:i])
                remaining = remaining[i:]
            # 对译文进行断句
            remaining = result[0]['translations'][0]['text']
            for i in sentLen['transSentLen']:
                # Bing会在译文的每个句尾添加一个空格，这并不符合中文的标点习惯，所以去掉这个空格
                trans_break.append(remaining[:i].rstrip(' '))
                remaining = remaining[i:]
            trans = ''.join(trans_break)
            rtn = {'trans': trans, 'orig_break': orig_break, 'trans_break': trans_break}
        else:
            err_msg = "{}: {}: {}".format(engine, result['error']['code'], result['error']['message'])
    elif engine == 'google':
        try:
            result = google_trans(protected_texts)
            # 经测试，翻译成功时会带有'sentences'字段；失败时不带，也没有故障码
            if 'sentences' in result:
                # Google会对句子分组，完整的译文需要自行拼接
                orig_break = [i['orig'] for i in result['sentences']]
                trans_break = [i['trans'] for i in result['sentences']]
                trans = ''.join(trans_break)
                rtn = {'trans': trans, 'orig_break': orig_break, 'trans_break': trans_break}
            else:
                err_msg = "{}: {}: {}".format(engine, result['error_code'], result['error_msg'])
        except Exception as e:
            err_msg = "{}: {}: Exception: {}".format(engine, -2, repr(e))
    elif engine == 'claude':
        try:
            result = claude_translate(protected_texts)
            if 'error_code' not in result:
                rtn = {'trans': result}
            else:
                err_msg = "{}: {}: {}".format(engine, result['error_code'], result['error_msg'])
        except Exception as e:
            err_msg = "{}: {}: Exception: {}".format(engine, -2, repr(e))
    elif engine == 'groq':
        try:
            result = groq_translate(protected_texts)
            if 'error_code' not in result:
                rtn = {'trans': result}
            else:
                err_msg = "{}: {}: {}".format(engine, result['error_code'], result['error_msg'])
        except Exception as e:
            err_msg = "{}: {}: Exception: {}".format(engine, -2, repr(e))
    elif engine == 'openai_compatible':
        try:
            result = openai_compatible_translate(protected_texts)
            if 'error_code' not in result:
                rtn = {'trans': result}
            else:
                err_msg = "{}: {}: {}".format(engine, result['error_code'], result['error_msg'])
        except Exception as e:
            err_msg = "{}: {}: Exception: {}".format(engine, -2, repr(e))
    # else:
        # 配置文件中已经检查过翻译引擎，这里不再检查，因此如果使用不在列表中的翻译引擎，会出错
    # 如果err_msg非空，说明发生了错误，返回错误消息
    if err_msg != '':
        rtn = {'error': _sanitize_secret(err_msg)}
    else:
        rtn = _restore_translate_result(rtn, actress_mapping)
    return rtn


def bing_translate(texts, to='zh-Hans'):
    """使用Bing翻译文本（默认翻译为简体中文）"""
    api_url = "https://api.cognitive.microsofttranslator.com/translate"
    params = {'api-version': '3.0', 'to': to, 'includeSentenceLength': True}
    headers = {
        'Ocp-Apim-Subscription-Key': cfg.Translate.bing_key,
        'Ocp-Apim-Subscription-Region': 'global',
        'Content-type': 'application/json',
        'X-ClientTraceId': str(uuid.uuid4())
    }
    body = [{'text': texts}]
    r = requests.post(api_url, params=params, headers=headers, json=body)
    result = r.json()
    return result


def baidu_translate(texts, to='zh'):
    """使用百度翻译文本（默认翻译为简体中文）"""
    api_url = "https://api.fanyi.baidu.com/api/trans/vip/translate"
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    appid = cfg.Translate.baidu_appid
    appkey = cfg.Translate.baidu_key
    salt = random.randint(0, 0x7FFFFFFF)
    sign_input = appid + texts + str(salt) + appkey
    sign = md5(sign_input.encode('utf-8')).hexdigest()
    payload = {'appid': appid, 'q': texts, 'from': 'auto', 'to': to, 'salt': salt, 'sign': sign}
    # 由于百度标准版限制QPS为1，连续翻译标题和简介会超限，因此需要添加延时
    now = time.perf_counter()
    last_access = getattr(baidu_translate, '_last_access', -1)
    wait = 1.0 - (now - last_access)
    if wait > 0:
        time.sleep(wait)
    r = requests.post(api_url, params=payload, headers=headers)
    result = r.json()
    baidu_translate._last_access = time.perf_counter()
    return result


_google_trans_wait = 60
def google_trans(texts, to='zh-CN'):
    """使用Google翻译文本（默认翻译为简体中文）"""
    # API: https://www.jianshu.com/p/ce35d89c25c3
    # client参数的选择: https://github.com/lmk123/crx-selection-translate/issues/223#issue-184432017
    global _google_trans_wait
    url = "https://translate.google.com.hk/translate_a/single"
    params = {
        'client': 'gtx',
        'dt': 't',
        'dj': '1',
        'ie': 'UTF-8',
        'sl': 'ja',
        'tl': to,
        'q': texts,
    }
    r = requests.get(url, params=params, proxies=cfg.Network.proxy)
    while r.status_code == 429:
        logger.warning(f"HTTP {r.status_code}: {r.reason}: Google翻译请求超限，将等待{_google_trans_wait}秒后重试")
        time.sleep(_google_trans_wait)
        r = requests.get(url, params=params, proxies=cfg.Network.proxy)
        if r.status_code == 429:
            _google_trans_wait += random.randint(60, 90)
    if r.status_code == 200:
        result = r.json()
    else:
        result = {'error_code': r.status_code, 'error_msg': r.reason}
    time.sleep(4) # Google翻译的API有QPS限制，因此需要等待一段时间
    return result

def claude_translate(texts, to="zh_CN"):
    """使用Claude翻译文本（默认翻译为简体中文）"""
    api_url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": cfg.Translate.claude_key,
        "context-type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    data = {
        "model": "claude-3-haiku-20240307",
        "system": f"Translate the following Japanese paragraph into {to}, while leaving non-Japanese text, names, or text that does not look like Japanese untranslated. Reply with the translated text only, do not add any text that is not in the original content.",
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": texts}],
    }
    r = requests.post(api_url, headers=headers, json=data)
    if r.status_code == 200:
        result = r.json().get("content", [{}])[0].get("text", "").strip()
    else:
        result = {
            "error_code": r.status_code,
            "error_msg": r.json().get("error", {}).get("message", r.reason),
        }
    return result

def groq_translate(texts, to="zh_CN"):
    """使用Groq翻译文本（默认翻译为简体中文）"""
    api_url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg.Translate.groq_key}",
    }
    data = {
         "messages": [
           {
             "role": "system",
             "content": f"Translate the following Japanese paragraph into {to}, while leaving non-Japanese text, names, or text that does not look like Japanese untranslated. Reply with the translated text only, do not add any text that is not in the original content."
           },
           {
             "role": "user",
             "content": texts
           }
         ],
         "model": "llama-3.1-70b-versatile",
         "temperature": 0,
         "max_tokens": 1024,
    }
    r = requests.post(api_url, headers=headers, json=data)
    if r.status_code == 200:
        if 'error' in r.json():
            result = {
                "error_code": r.status_code,
                "error_msg": r.json().get("error", {}).get("message", ""),
            }
        else:
            result = r.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
    else:
        result = {
            "error_code": r.status_code,
            "error_msg": r.reason,
        }
    return result


def _openai_compatible_chat_url(api_url):
    api_url = (api_url or '').strip().rstrip('/')
    if api_url.endswith('/chat/completions'):
        return api_url
    if api_url.endswith('/v1'):
        return api_url + '/chat/completions'
    return api_url


def _openai_compatible_system_prompt(to):
    default_prompt = (
        f"Translate the following Japanese paragraph into {to}. "
        "Translate Japanese person names into common Simplified Chinese names when possible; "
        "for kana-only names, transliterate them naturally into Simplified Chinese. "
        "Keep product codes, model numbers, Latin abbreviations, and non-Japanese text unchanged. "
        "Reply with the translated text only, do not add any text that is not in the original content."
    )
    prompt = getattr(cfg.Translate, 'openai_compatible_system_prompt', '').strip()
    if prompt:
        prompt = prompt.replace('\\n', '\n').replace('{to}', to)
    else:
        prompt = default_prompt
    extra_prompt = getattr(cfg.Translate, 'openai_compatible_extra_prompt', '').strip()
    if extra_prompt:
        logger.debug('OpenAI兼容中转站翻译已启用额外提示词')
        extra_prompt = extra_prompt.replace('\\n', '\n')
        prompt += "\nAdditional translation requirements:\n" + extra_prompt
    return prompt


def openai_compatible_translate(texts, to="zh_CN"):
    """使用OpenAI兼容的第三方中转站翻译文本"""
    api_url = _openai_compatible_chat_url(cfg.Translate.openai_compatible_api_url)
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg.Translate.openai_compatible_key}",
    }
    data = {
        "messages": [
            {
                "role": "system",
                "content": _openai_compatible_system_prompt(to),
            },
            {
                "role": "user",
                "content": texts,
            },
        ],
        "model": cfg.Translate.openai_compatible_model,
        "temperature": 0,
        "max_tokens": 2048,
    }
    timeout = max(getattr(cfg.Network, 'timeout', 10), 30)
    r = requests.post(api_url, headers=headers, json=data, proxies=cfg.Network.proxy, timeout=timeout)
    try:
        body = r.json()
    except Exception:
        body = {}
    if r.status_code == 200 and 'error' not in body:
        result = body.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
        if result:
            return result
        return {
            "error_code": -1,
            "error_msg": "OpenAI兼容接口返回为空",
        }
    return {
        "error_code": r.status_code,
        "error_msg": body.get("error", {}).get("message", r.reason),
    }

if __name__ == "__main__":
    import json
    orig = "Hello World! World Hello!"
    for engine in ('google', 'bing', 'baidu'):
        res = translate(orig, engine)
        print(f"{engine}: ", json.dumps(res, indent=2, ensure_ascii=False))
