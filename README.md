# nhpwr-main-backlinks

主站 www.nhpwr.cn 的 API 外链持续发布仓库（GitHub Actions）。

- `_backlinks/api_publish.py`：通过公开内容发布 API 发布含主站链接的文章页
  （telegra.ph / graph.org 为主，另含 glanote.com / rentry.co / dpaste.com / envs.sh / paste.rs / paste.c-net.org，共 8 个平台，每平台目标 10000 页），状态断点续跑。
- `_backlinks/api_kw_main.json`：内容池（主站 ai-index 的 9756 条文章/产品条目 + 产品列表）。
- `_backlinks/logs/api_publish_state.json`：累计发布记录。
- `.github/workflows/api-backlinks.yml`：每 30 分钟调度 + 手动触发，目标累计 10000 页。
