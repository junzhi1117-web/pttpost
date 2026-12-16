# pttpost

在終端機讀 PTT（批踢踢實業坊）、在看板發文的小工具。

- **讀**：列出看板文章、看板內搜尋、讀文章與推文。走 PTT 官方網頁版 www.ptt.cc，不用登入，可輸出 JSON。
- **發文**：走 PTT 官方 WebSocket（term.ptt.cc 用的同一個入口）登入發文，先試發看畫面、確認後再正式送出。

只依賴 [websockets](https://github.com/python-websockets/websockets)（BSD-3-Clause）與 [keyring](https://github.com/jaraco/keyring)（MIT），其餘全是 Python 標準函式庫。MIT 授權。

## 安裝

```bash
uv tool install git+https://github.com/junzhi1117-web/pttpost
```

或 clone 下來 `uv run pttpost ...`。需要 Python 3.11 以上。

## 讀文

```bash
pttpost list iOS                      # 最新一頁
pttpost list iOS --pages 3 --json     # 往前 3 頁，輸出 JSON
pttpost search iOS "聖經"             # 看板內搜尋
pttpost search iOS "author:someone"   # 也支援 thread:標題、recommend:10
pttpost read https://www.ptt.cc/bbs/iOS/M.1796719217.A.ECB.html
```

## 發文

```bash
pttpost probe                         # 測試連線，印出 PTT 登入畫面

pttpost login                         # 登入一次，密碼存進系統鑰匙圈（macOS Keychain 等），之後不用再輸入
pttpost logout                        # 清除儲存的帳號密碼
pttpost delete --board iOS --url <文章網址> --expect "標題片段"   # 刪自己的文；游標那行不含 expect 就不刪

# 沒有 login 過，帳號、密碼會在執行時詢問（密碼不會顯示）；也可以設 PTT_ID、PTT_PASSWORD
pttpost post --board iOS --category 6 \
  --title "標題（不含 [分類] 前綴）" --file body.txt --dry-run   # 試發：打完內文就放棄，印出編輯器畫面
pttpost post --board iOS --category 6 \
  --title "標題（不含 [分類] 前綴）" --file body.txt             # 正式送出
```

- 標題連分類前綴最多 44 bytes（Big5，中文字算 2），超過會被 PTT 截斷，所以工具會先擋下不發。
- `--category`：發文時選的分類編號（例如 iOS 板 `6` 是 `[iAPP]`）。看板沒有分類就省略。
- 看板若會自動帶入發文範本，工具會先清空再貼上你的內文，所以內文檔要自己包含版規要求的欄位。
- Big5 沒有的字（例如 í）會改成不帶重音的字（i），試發時會列出被替換的字。
- 遇到「重複登入」預設不踢掉其他連線；要踢加 `--kick-others`。

## 請遵守版規

每個看板對自我推廣、廣告、重複發文的規定都不一樣，違規可能被刪文、水桶甚至退文。發文前先讀該板置底的板規，同一篇內容不要在短時間內到處發。這個工具不提供自動推文、大量發文或繞過任何限制的功能。

## 授權

MIT
