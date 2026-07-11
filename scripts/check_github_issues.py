#!/usr/bin/env python3
"""
check_github_issues.py — 監看 GitHub Issues 動態並回報。

主動檢查指定 GitHub Issues 的狀態與回覆數變化，
有更新時輸出變動內容，否則輸出「無新動態」。

關注 Issues：
  - #47720：fallback notification hook
  - #49137：rich_messages table issue

資料來源：https://api.github.com/repos/NousResearch/hermes-agent/issues/{number}
輸出：stdout
快取：~/.hermes/scripts/_issue_cache.json（用於比對狀態與回覆數變化）
Token：讀取 C:/Users/Claw/Documents/GitHubPersonalAccessToken(classic).txt
"""
import urllib.request, json, os

TOKEN_FILE = 'C:/Users/Claw/Documents/GitHubPersonalAccessToken(classic).txt'
ISSUES = [47720, 49137]
CACHE_FILE = os.path.expanduser('~/AppData/Local/hermes/scripts/_issue_cache.json')

def get_token():
    with open(TOKEN_FILE, 'rb') as f:
        return f.read().strip().decode()

def fetch_issue(token, num):
    req = urllib.request.Request(
        f'https://api.github.com/repos/NousResearch/hermes-agent/issues/{num}',
        headers={'Authorization': f'token {token}', 'Accept': 'application/vnd.github.v3+json'}
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())

def main():
    token = get_token()
    
    # Load previous state
    prev = {}
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE) as f:
            prev = json.load(f)
    
    new_updates = []
    current = {}
    
    for num in ISSUES:
        issue = fetch_issue(token, num)
        key = str(num)
        current[key] = {
            'state': issue['state'],
            'comments': issue['comments'],
            'title': issue['title'],
            'html_url': issue['html_url']
        }
        
        # Check for changes
        if key in prev:
            p = prev[key]
            if p['state'] != issue['state']:
                new_updates.append(f"#{num} [{issue['state'].upper()}] {issue['title']}")
            if p['comments'] != issue['comments']:
                new_updates.append(f"#{num} 新回覆 x{issue['comments']} → {issue['html_url']}")
        else:
            new_updates.append(f"#{num} 首次追蹤，狀態: {issue['state']}")
    
    # Save current state
    with open(CACHE_FILE, 'w') as f:
        json.dump(current, f, indent=2)
    
    if new_updates:
        print("GitHub Issues 更新：")
        for u in new_updates:
            print(f"  • {u}")
    else:
        print("兩個 Issue 都還沒有新動態（每12小時檢查一次）")

if __name__ == '__main__':
    main()
