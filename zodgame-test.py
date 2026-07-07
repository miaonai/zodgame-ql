#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Zodgame 自动签到 + 广告任务 (青龙面板版 - 测试版)
cron: 30 7 * * *
new Env('Zodgame测试');

纯 HTTP 实现，无需浏览器依赖。
环境变量: ZODGAME_COOKIE  (单账号，完整 Cookie 字符串)
           ZODGAME_DEBUG=0 (可选，关闭调试日志)

改造自:
 - zodgame.py (青龙签到脚本)
 - zodgame_checkin (GitHub Actions 版，含 Bux 广告任务)
"""

import os
import re
import sys
import time
from urllib.parse import urljoin

import requests

# ============ 配置 ============
BASE_URL = 'https://zodgame.xyz'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9',
}

HEADERS_FORM = {
    **HEADERS,
    'Content-Type': 'application/x-www-form-urlencoded',
    'Origin': BASE_URL,
}

META_COUNTDOWN = 3         # 匹配广告页 META CONTENT="3" 读秒
POST_UPDATE_WAIT = 2       # update 后到 check 的缓冲秒数
CHECK_RETRY_WAIT = 3       # check 失败后重试等待秒数
CHECK_RETRY_MAX = 1        # check 最大重试次数
TASK_INTERVAL = 2          # 任务间间隔秒数
REQUEST_TIMEOUT = 30       # 请求超时秒数
DEBUG_DUMP_LEN = 2000      # 调试模式下 dump HTML 的最大长度

# 测试版默认开启调试，可通过 ZODGAME_DEBUG=0 关闭
DEBUG = os.environ.get('ZODGAME_DEBUG', '1').strip() != '0'

# ============ 调试工具 ============

_dump_counter = 0

def _dump(label, html, context_before=0, context_after=0):
    """
    调试输出: 将 HTML 片段打印到日志。
    label: 描述标签
    html: 完整 HTML 文本
    context_before/after: 如果指定了关键字，提取上下文
    """
    if not DEBUG:
        return

    global _dump_counter
    _dump_counter += 1

    text = html
    snippet = text[:DEBUG_DUMP_LEN]
    if len(text) > DEBUG_DUMP_LEN:
        snippet += f'\n... [截断，共 {len(text)} 字符]'

    print(f'\n  ┌─ [DEBUG #{_dump_counter}] {label} ─{"─" * 30}')
    for line in snippet.split('\n')[:60]:
        print(f'  │ {line}')
    print(f'  └{"─" * 50}\n')


def _check_cloudflare(html):
    """检测页面是否被 Cloudflare 拦截"""
    if 'Just a moment' in html or 'cf-browser-verify' in html:
        return True
    if 'Checking your browser' in html and 'cf-challenge' in html:
        return True
    return False

# ============ 工具函数 ============

def _parse_cookie(cookie_str):
    """将 Cookie 字符串解析为字典"""
    cookies = {}
    for item in cookie_str.split(';'):
        item = item.strip()
        if '=' in item:
            k, v = item.split('=', 1)
            cookies[k.strip()] = v.strip()
    return cookies


def _get_formhash(session):
    """从首页提取 formhash，失败返回 None"""
    try:
        r = session.get(f'{BASE_URL}/', headers=HEADERS, timeout=REQUEST_TIMEOUT)
        if r.status_code != 200:
            print(f'  ⚠️ 首页返回状态码: {r.status_code}')
            if r.status_code in (403, 503):
                _dump(f'首页被拦截 (状态码 {r.status_code})', r.text)
            return None

        # 先检查是否被 Cloudflare 拦截
        if _check_cloudflare(r.text):
            print('  ❌ 首页被 Cloudflare 拦截')
            _dump('首页 Cloudflare 页面', r.text)
            return None

        match = re.search(
            r'<input\s+type="hidden"\s+name="formhash"\s+value="([^"]+)"',
            r.text
        )
        if match:
            formhash = match.group(1)
            print(f'  formhash: {formhash}')
            return formhash
        else:
            print('  ❌ 未能从页面提取 formhash')
            # Debug: 检查页面是否真的是论坛首页
            is_login = '用户名' in r.text or '登录' in r.text
            has_discuz = 'Discuz!' in r.text or 'discuz' in r.text.lower()
            print(f'  [诊断] 页面含"用户名/登录"={is_login}, 含"Discuz"={has_discuz}, 页面长度={len(r.text)}')
            _dump('首页 HTML (formhash 提取失败)', r.text)
            return None
    except Exception as e:
        print(f'  ❌ 获取 formhash 失败: {e}')
        _dump(f'首页请求异常: {e}', '（无响应体）')
        return None


# ============ 签到 ============

def do_sign_in(session, formhash):
    """执行签到，返回是否成功"""
    data = f'formhash={formhash}&qdxq=shuai'
    sign_url = f'{BASE_URL}/plugin.php?id=dsu_paulsign:sign&operation=qiandao&infloat=1&inajax=1'

    try:
        r = session.post(sign_url, headers=HEADERS_FORM, data=data, timeout=REQUEST_TIMEOUT)

        if '恭喜你签到成功' in r.text:
            print('  ✅ 签到成功！')
            return True
        elif '您今日已经签到，请明天再来' in r.text:
            print('  ℹ️ 今日已签到，无需重复')
            return True
        else:
            print(f'  ⚠️ 签到返回未知内容 (状态码: {r.status_code})')
            _dump('签到响应体 (未知状态)', r.text)
            return False
    except Exception as e:
        print(f'  ❌ 签到请求失败: {e}')
        return False


# ============ Bux 广告任务 ============

def do_bux_tasks(session, formhash):
    """完成 Bux 广告任务并领取奖励 (纯 HTTP 实现)"""

    bux_url = f'{BASE_URL}/plugin.php?id=jnbux'

    # ---- Step 1: 进入 Bux 任务页面 ----
    print('  进入广告任务页面...')
    try:
        r = session.get(bux_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    except Exception as e:
        print(f'  ❌ 无法访问广告任务页面: {e}')
        return False

    print(f'  状态码: {r.status_code}, 页面长度: {len(r.text)}')

    if _check_cloudflare(r.text):
        print('  ❌ 遇到 Cloudflare 人机验证')
        _dump('Bux 页 Cloudflare 拦截', r.text)
        return False

    # 检查是否成功访问到了 Bux 页面
    if 'jnbux' not in r.text and 'BUX' not in r.text and '点币' not in r.text:
        print('  ⚠️ Bux 页面内容异常，可能未正确加载')
        _dump('Bux 页面内容异常', r.text)

    # ---- Step 2: 首次参与任务（如页面显示"开始参与任务"） ----
    if '开始参与任务' in r.text:
        print('  首次参与，正在加入广告任务...')
        join_url = f'{BASE_URL}/plugin.php?id=jnbux:jnbux&do=join&formhash={formhash}'
        try:
            session.get(join_url, headers={**HEADERS, 'Referer': bux_url}, timeout=REQUEST_TIMEOUT)
            time.sleep(1)
            r = session.get(bux_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            if _check_cloudflare(r.text):
                print('  ❌ 加入任务后遇到 Cloudflare 验证')
                _dump('加入任务后 Cloudflare', r.text)
                return False
            print('  ✅ 已加入广告任务')
        except Exception as e:
            print(f'  ❌ 加入任务失败: {e}')
            return False

    # ---- Step 3: 提取所有待完成的任务 ----
    # 页面中的任务链接格式:
    # <a href="javascript:;" onclick="openNewWindow任务1();showWindow('check','...')">参与任务</a>
    task_pattern = (
        r'<a[^>]*href="javascript:;"\s*'
        r'onclick="([^"]*)"[^>]*>'
        r'\s*参与任务\s*'
        r'</a>'
    )
    tasks = re.findall(task_pattern, r.text)

    if not tasks:
        # 检查是否真的完成了，还是匹配模式不对
        if '参与任务' in r.text:
            print('  ⚠️ 页面包含"参与任务"文字但正则未匹配到，可能是页面结构变化')
            _dump('Bux 页面 HTML (任务匹配失败)', r.text)
        else:
            print('  所有广告任务均已完成 ✅')
            _show_balance(r.text)
        return True

    print(f'  发现 {len(tasks)} 个待完成广告任务\n')

    success_count = 0
    for idx, onclick in enumerate(tasks):
        task_no = idx + 1
        print(f'  --- 广告任务 {task_no}/{len(tasks)} ---')
        print(f'    onclick: {onclick[:120]}')

        # 3a. 从 onclick 提取 JavaScript 函数名
        func_match = re.search(r'(openNewWindow[^(]+)\(\)', onclick)
        if not func_match:
            print(f'    ❌ 无法解析 onclick 中的函数名')
            _dump(f'任务 {task_no} onclick 解析失败', onclick)
            continue

        func_name = func_match.group(1)
        func_name_escaped = re.escape(func_name)
        print(f'    函数名: {func_name}')

        # 3b. 从页面 <script> 标签中提取 window.open 的广告跳转 URL
        ad_url_pattern = (
            rf'function\s+{func_name_escaped}\s*\(\s*\)\s*'
            r'\{[^}]*?'
            r'window\.open\("([^"]+)"'
        )
        ad_match = re.search(ad_url_pattern, r.text, re.DOTALL)
        if not ad_match:
            alt_pattern = (
                rf'function\s+{func_name_escaped}\s*\(\s*\)'
                r'[\s\S]*?'
                r'window\.open\("([^"]+)"'
            )
            ad_match = re.search(alt_pattern, r.text)
            if not ad_match:
                print(f'    ❌ 无法从 script 中提取广告 URL')
                # Debug: 搜索页面中所有包含该函数名的 script 片段
                script_chunks = re.findall(
                    rf'<script[^>]*>[\s\S]*?{func_name_escaped}[\s\S]*?</script>',
                    r.text, re.IGNORECASE
                )
                if script_chunks:
                    for i, chunk in enumerate(script_chunks):
                        _dump(f'任务 {task_no} 相关 script #{i+1}', chunk)
                else:
                    _dump(f'任务 {task_no} 页面全文 (未找到 {func_name})', r.text)
                continue

        ad_path = ad_match.group(1)
        ad_url = urljoin(BASE_URL + '/', ad_path)
        ad_short = ad_path.split("/")[-1] if "/" in ad_path else ad_path[:60]
        print(f'    广告URL: {ad_url}')

        # 3c. 访问广告跳转页 → 等 META 读秒 → 通知 update → 领取 check
        try:
            ad_resp = session.get(
                ad_url,
                headers={**HEADERS, 'Referer': bux_url},
                allow_redirects=True,
                timeout=REQUEST_TIMEOUT
            )
            print(f'    广告页状态码: {ad_resp.status_code}, 最终URL: {ad_resp.url}')

            if _check_cloudflare(ad_resp.text):
                print(f'    ⚠️ 广告页被 Cloudflare 拦截')
                _dump(f'任务 {task_no} 广告页 Cloudflare', ad_resp.text)
                continue

            if '成功！' in ad_resp.text:
                print(f'    ✓ 广告页返回"成功！"')
            else:
                print(f'    ✓ 广告页已加载')

            # 模拟 META refresh 的倒计时（匹配 CONTENT="3"）
            print(f'    等待 META 读秒...')
            time.sleep(META_COUNTDOWN)

            # 提取 <META CONTENT="3;URL=do=update&..."> 并请求
            meta_match = re.search(
                r'<meta\s+[^>]*?http-equiv\s*=\s*["\']?\s*refresh\s*["\']?\s*[^>]*?'
                r'content\s*=\s*["\']?\s*\d+\s*;\s*url\s*=\s*([^\s"\'<>]+)',
                ad_resp.text, re.IGNORECASE
            )
            if meta_match:
                update_path = meta_match.group(1)
                update_url = urljoin(BASE_URL + '/', update_path)
                print(f'    更新URL: {update_url}')
                try:
                    update_resp = session.get(
                        update_url,
                        headers={**HEADERS, 'Referer': ad_url},
                        timeout=REQUEST_TIMEOUT
                    )
                    print(f'    更新URL 状态码: {update_resp.status_code}')
                except Exception as e:
                    print(f'    ⚠️ 更新URL 请求失败: {e}')
            else:
                print(f'    ⚠️ 未找到 META refresh 更新URL')
                if DEBUG:
                    _dump(f'任务 {task_no} 广告页 (未找到 META refresh)', ad_resp.text)
        except Exception as e:
            print(f'    ❌ 广告页请求失败: {e}')
            continue

        time.sleep(POST_UPDATE_WAIT)

        # 3d. 提取 check URL 并领取奖励（支持失败重试）
        check_match = re.search(r"showWindow\('check',\s*'([^']+)'\)", onclick)
        if not check_match:
            print(f'    ❌ 无法从 onclick 提取 check URL')
            _dump(f'任务 {task_no} onclick (check URL 提取失败)', onclick)
            continue

        check_path = check_match.group(1)
        check_url = urljoin(BASE_URL + '/', check_path)
        print(f'    CheckURL: {check_url}')

        task_ok = False
        for retry in range(CHECK_RETRY_MAX + 1):
            if retry > 0:
                print(f'    重试 check ({retry}/{CHECK_RETRY_MAX})...')
                time.sleep(CHECK_RETRY_WAIT)

            try:
                check_resp = session.get(
                    check_url,
                    headers={**HEADERS, 'Referer': ad_url},
                    timeout=REQUEST_TIMEOUT
                )
                print(f'    Check 状态码: {check_resp.status_code}')

                if '检查成功' in check_resp.text or '积分已经加入' in check_resp.text:
                    print(f'    ✅ 任务 {task_no} 领取成功！')
                    success_count += 1
                    task_ok = True
                    break
                elif 'BUX广告点击赚积分' in check_resp.text:
                    # 返回主页标题，可能还没处理完
                    if retry < CHECK_RETRY_MAX:
                        continue
                    else:
                        print(f'    ⚠️ 任务 {task_no} 未确认到账（已重试）')
                        if DEBUG:
                            _dump(f'任务 {task_no} check 最终响应 (未确认到账)', check_resp.text)
                elif '请' in check_resp.text and '后再' in check_resp.text:
                    print(f'    ⚠️ 任务 {task_no} 被要求等待（观看时长不足？）')
                    _dump(f'任务 {task_no} check 响应 (等待提示)', check_resp.text)
                    break
                else:
                    print(f'    ⚠️ 领取状态不确定')
                    _dump(f'任务 {task_no} check 未知响应', check_resp.text)
                    break
            except Exception as e:
                print(f'    ❌ Check 请求失败: {e}')
                if retry < CHECK_RETRY_MAX:
                    continue
                break

        time.sleep(TASK_INTERVAL)

    # ---- Step 5: 显示最终余额 ----
    print()
    try:
        r = session.get(bux_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        _show_balance(r.text)
    except Exception:
        pass

    print(f'  广告任务完成: {success_count}/{len(tasks)}')
    return True


def _show_balance(html):
    """从页面提取并显示点币余额"""
    patterns = [
        r'点币[：:]\s*(\d+)',
        r'<li[^>]*>[^<]*点币[^<]*(\d+)',
        r'点币[：:][^<]*?(\d+)',
    ]
    for pattern in patterns:
        match = re.search(pattern, html)
        if match:
            print(f'  💰 当前点币余额: {match.group(1)}')
            return
    print('  💰 未能获取点币余额')
    _dump('Bux 页面 (余额提取失败)', html)


# ============ 主流程 ============

def main():
    # 读取环境变量
    cookie_str = os.environ.get('ZODGAME_COOKIE', '').strip()
    if not cookie_str:
        print('❌ 请在青龙面板环境变量中设置 ZODGAME_COOKIE')
        sys.exit(1)

    cookies = _parse_cookie(cookie_str)
    if not cookies:
        print('❌ Cookie 解析为空，请检查格式 (key1=value1; key2=value2)')
        sys.exit(1)

    # 创建持久化 Session（自动管理同域 Cookie）
    session = requests.Session()
    session.cookies.update(cookies)

    print('=' * 45)
    print('  Zodgame 签到+广告任务 [测试版]')
    print(f'  调试模式: {"ON" if DEBUG else "OFF"}')
    print('=' * 45)

    # 1. 获取 formhash
    print('\n📌 获取 formhash')
    formhash = _get_formhash(session)
    if not formhash:
        print('Cookie 可能已过期，请在青龙面板更新后重试')
        sys.exit(1)

    # 2. 签到
    print('\n📌 签到')
    do_sign_in(session, formhash)

    # 3. 广告任务
    print('\n📌 广告任务')
    do_bux_tasks(session, formhash)

    print('\n' + '=' * 45)
    print('  全部完成！')
    print('=' * 45)


if __name__ == '__main__':
    main()
