#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Zodgame 自动签到 + 广告任务 (青龙面板版)
cron: 30 7 * * *
new Env('Zodgame自动签到');

纯 HTTP 实现，无需浏览器依赖。
环境变量: ZODGAME_COOKIE  (单账号，完整 Cookie 字符串)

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
            print('  ❌ 未能从页面提取 formhash，Cookie 可能已过期')
            return None
    except Exception as e:
        print(f'  ❌ 获取 formhash 失败: {e}')
        return None


def _check_cloudflare(html):
    """检测页面是否被 Cloudflare 拦截"""
    if 'Just a moment' in html or 'cf-browser-verify' in html:
        return True
    if 'Checking your browser' in html and 'cf-challenge' in html:
        return True
    return False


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
            print(f'  ⚠️ 签到状态未知: {r.text[:150]}')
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

    if _check_cloudflare(r.text):
        print('  ❌ 遇到 Cloudflare 人机验证，当前环境无法通过')
        print('    提示: 可尝试在依赖管理中安装 cloudscraper 后重试')
        return False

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
        print('  所有广告任务均已完成 ✅')
        _show_balance(r.text)
        return True

    print(f'  发现 {len(tasks)} 个待完成广告任务\n')

    success_count = 0
    for idx, onclick in enumerate(tasks):
        task_no = idx + 1
        print(f'  --- 广告任务 {task_no}/{len(tasks)} ---')

        # 3a. 从 onclick 提取 JavaScript 函数名
        func_match = re.search(r'(openNewWindow[^(]+)\(\)', onclick)
        if not func_match:
            print(f'    ❌ 无法解析 onclick: {onclick[:60]}')
            continue

        func_name = func_match.group(1)
        func_name_escaped = re.escape(func_name)

        # 3b. 从页面 <script> 标签中提取 window.open 的广告跳转 URL
        # 原始 JS: function openNewWindowXXX() { window.open("path", "newwindow") }
        ad_url_pattern = (
            rf'function\s+{func_name_escaped}\s*\(\s*\)\s*'
            r'\{[^}]*?'
            r'window\.open\("([^"]+)"'
        )
        ad_match = re.search(ad_url_pattern, r.text, re.DOTALL)
        if not ad_match:
            # 宽松匹配: 跨多行 script 块
            alt_pattern = (
                rf'function\s+{func_name_escaped}\s*\(\s*\)'
                r'[\s\S]*?'
                r'window\.open\("([^"]+)"'
            )
            ad_match = re.search(alt_pattern, r.text)
            if not ad_match:
                print(f'    ❌ 无法从 script 中提取广告 URL')
                continue

        ad_path = ad_match.group(1)
        ad_url = urljoin(BASE_URL + '/', ad_path)
        ad_short = ad_path.split("/")[-1] if "/" in ad_path else ad_path[:60]
        print(f'    广告URL: .../{ad_short}')

        # 3c. 访问广告跳转页 → 等 META 读秒 → 通知 update → 领取 check
        try:
            ad_resp = session.get(
                ad_url,
                headers={**HEADERS, 'Referer': bux_url},
                allow_redirects=True,
                timeout=REQUEST_TIMEOUT
            )
            if _check_cloudflare(ad_resp.text):
                print(f'    ⚠️ 广告页被 Cloudflare 拦截')
                continue

            if '成功！' in ad_resp.text:
                print(f'    ✓ 广告页返回"成功！"')
            else:
                print(f'    ✓ 广告页已加载 (状态码: {ad_resp.status_code})')

            # 模拟 META refresh 的 3 秒倒计时（服务端可能校验观看时长）
            time.sleep(META_COUNTDOWN)

            # 提取 <META CONTENT="3;URL=do=update&..."> 并请求，通知服务端观看完成
            meta_match = re.search(
                r'<meta\s+[^>]*?http-equiv\s*=\s*["\']?\s*refresh\s*["\']?\s*[^>]*?'
                r'content\s*=\s*["\']?\s*\d+\s*;\s*url\s*=\s*([^\s"\'<>]+)',
                ad_resp.text, re.IGNORECASE
            )
            if meta_match:
                update_path = meta_match.group(1)
                update_url = urljoin(BASE_URL + '/', update_path)
                try:
                    session.get(
                        update_url,
                        headers={**HEADERS, 'Referer': ad_url},
                        timeout=REQUEST_TIMEOUT
                    )
                    print(f'    ✓ 已通知服务端观看完成')
                except Exception:
                    pass
            else:
                print(f'    ⚠️ 未找到 META refresh 更新URL')
        except Exception as e:
            print(f'    ❌ 广告页请求失败: {e}')
            continue

        time.sleep(POST_UPDATE_WAIT)

        # 3d. 提取 check URL 并领取奖励（支持失败重试）
        check_match = re.search(r"showWindow\('check',\s*'([^']+)'\)", onclick)
        if not check_match:
            print(f'    ❌ 无法从 onclick 提取 check URL')
            continue

        check_path = check_match.group(1)
        check_url = urljoin(BASE_URL + '/', check_path)
        check_short = check_path.split("/")[-1] if "/" in check_path else check_path[:60]
        print(f'    CheckURL: .../{check_short}')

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

                if '检查成功' in check_resp.text or '积分已经加入' in check_resp.text:
                    print(f'    ✅ 任务 {task_no} 领取成功！')
                    success_count += 1
                    task_ok = True
                    break
                elif 'BUX广告点击赚积分' in check_resp.text:
                    # 返回主页标题而非确认消息，可能服务端还没处理完
                    if retry < CHECK_RETRY_MAX:
                        continue
                    else:
                        print(f'    ⚠️ 任务 {task_no} 未确认到账（已重试）')
                else:
                    print(f'    ⚠️ 任务 {task_no} 领取状态未知: {check_resp.text[:100]}')
                    break
            except Exception as e:
                print(f'    ❌ Check 请求失败: {e}')
                if retry < CHECK_RETRY_MAX:
                    continue
                break

        # 任务间短暂间隔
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
    print('  Zodgame 自动签到 + 广告任务')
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
