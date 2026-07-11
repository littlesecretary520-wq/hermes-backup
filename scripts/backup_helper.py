"""備份助手（backup_helper.py）。

每週自動執行一次本地備份：
1. 檢查當週是否已做過備份，是則跳過
2. 刪除 30 天前的舊備份 zip
3. 將 Hermes 設定檔（.json、.env）、skills 目錄壓縮成 zip
4. 寫入 backup_history.log 記錄

備份目的地：~/Documents/
"""

import os
import zipfile
import glob
import datetime


def execute_backup():
    """執行本地備份：檢查當週是否已備份 → 刪除30天前舊檔 → 壓縮 → 記錄 log。
    
    Returns:
        bool: True 表示備份成功或本週已做過（跳過），False 表示壓縮失敗。
    """
    # 1. 基礎參數設定
    source_dir = r"C:\Users\Claw\AppData\Local\hermes"
    backup_dir = r"C:\Users\Claw\Documents"
    today_str = datetime.datetime.now().strftime('%Y%m%d')
    zip_path = os.path.join(backup_dir, f"hermes_backup_{today_str}.zip")
    log_path = os.path.join(backup_dir, "backup_history.log")
    
    os.makedirs(backup_dir, exist_ok=True)

    # 4. 檢查當週是否已重複備份
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            if lines:
                last_line = lines[-1].strip()
                try:
                    last_date_str = last_line.split(" ")[0]
                    last_date = datetime.datetime.strptime(last_date_str, "%Y-%m-%d")
                    # 檢查是否為同一年的同一週
                    if last_date.isocalendar()[:2] == datetime.datetime.now().isocalendar():
                        print("🎀 報告老闆：本週本地備份已經做過囉，小秘書自動跳過！")
                        return True
                except Exception:
                    pass

    # 2. 自動移除一個月（30天）前的舊備份檔案
    print("🎀 正在檢查並清理一個月前的舊備份...")
    now = datetime.datetime.now()
    all_zips = glob.glob(os.path.join(backup_dir, "hermes_backup_*.zip"))
    
    for zip_file in all_zips:
        try:
            # 取得檔案的最後修改時間
            file_time = datetime.datetime.fromtimestamp(os.path.getmtime(zip_file))
            # 計算相差天數
            if (now - file_time).days > 30:
                os.remove(zip_file)
                print(f"🗑️ 已自動刪除過期備份：{os.path.basename(zip_file)}")
        except Exception as e:
            print(f"⚠️ 嘗試刪除舊檔案時失敗: {e}")

    # 1. 檔案壓縮
    print("🎀 正在壓縮 Hermes 重要設定與排程檔案...")
    files_to_zip = []
    search_patterns = [
        os.path.join(source_dir, "*.json"),
        os.path.join(source_dir, "*.env"),
        os.path.join(source_dir, "**", "*.json"),
        os.path.join(source_dir, "skills", "*.*")
    ]
    for pattern in search_patterns:
        files_to_zip.extend(glob.glob(pattern, recursive=True))

    files_to_zip = list(set(files_to_zip))
    # 排除日誌檔與壓縮檔自身
    files_to_zip = [f for f in files_to_zip if os.path.isfile(f) and not f.endswith('.log') and 'backup' not in f]

    if not files_to_zip:
        print("❌ 找不到任何 Hermes 的重要設定檔案！")
        return False

    try:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for file in files_to_zip:
                if os.path.exists(file):
                    arcname = os.path.relpath(file, source_dir)
                    zipf.write(file, arcname)
        
        # 3. 紀錄本地備份成功
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - 本地備份完成且清理舊檔\n")
            
        print("🎀 本地自動備份與舊檔清理大成功！")
        return True
        
    except Exception as e:
        print(f"❌ 壓縮或寫入紀錄失敗: {e}")
        return False

if __name__ == "__main__":
    if not execute_backup():
        print("🔄 觸發重試機制，重新執行本地備份流程...")
        execute_backup()
