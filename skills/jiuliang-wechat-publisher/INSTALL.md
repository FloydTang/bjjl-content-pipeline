# 九两公众号发布排版 Skill

## 安装到另一台设备

在新的 Codex 对话中发下面两条 GitHub 地址，请它用安装工具安装或更新：

- 公众号发布排版 [jiuliang-wechat-publisher](https://github.com/FloydTang/bjjl-content-pipeline/tree/main/skills/jiuliang-wechat-publisher)
- 公众号配图 [jiuliang-scenes](https://github.com/FloydTang/jiuliang-scenes)

公众号排版用 Codex 自带的 GitHub Skill 安装脚本。九两场景图用完整 Git 克隆，一次取齐规则、参考图和角色素材。已安装同名 Skill 时，先保留自己的修改或备份旧版本。

```bash
python3 ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py \
  --repo FloydTang/bjjl-content-pipeline --path skills/jiuliang-wechat-publisher
mkdir -p ~/.codex/skills
git clone --depth 1 https://github.com/FloydTang/jiuliang-scenes.git ~/.codex/skills/jiuliang-scenes
```

新开对话，说「用 `jiuliang-wechat-publisher` 给这篇公众号文章排版」或「用 `jiuliang-scenes` 规划配图」。

## 排版与同步

- 本地排版可直接使用，运行校验脚本需要 Python 3.10 或以上。生成品牌配图时安装 [`jiuliang-scenes`](https://github.com/FloydTang/jiuliang-scenes)。已有图片可直接沿用。
- 正式稿的二维码和 Logo 使用自己的官方原件。二维码按项目需要放入文章包的 `images/`，并在 `package.json` 指向实际位置。
- 同步到公众号草稿箱还需要另行配置公众号 AppID、AppSecret 和固定出口 SSH 凭证。凭证从自己的安全位置配置，安装包不携带。将固定出口 IP 加入目标公众号的 IP 白名单。
- 草稿同步在 macOS 上使用 `bash`、`ssh`、`curl`、`proxychains4` 和 Python 3.10+。凭证文件默认是 `~/.openclaw/workspace/.env.wechat`。可通过 `--env` 指定其他位置，通过 `WECHAT_FIXED_VPS_SSH_KEY` 指定新设备自己的已授权密钥。
- 先用 `--preflight-only` 核验连通和公众号权限。验证后再同步草稿，详情见 `references/publish-workflow.md`。

同步前设置本机的固定出口参数：

```bash
export WECHAT_FIXED_VPS_HOST="你的固定出口地址"
# 如非默认 SSH 配置，再设置 WECHAT_FIXED_VPS_SSH_USER、
# WECHAT_FIXED_VPS_SSH_PORT 和 WECHAT_FIXED_VPS_SSH_KEY
bash ~/.codex/skills/jiuliang-wechat-publisher/scripts/wechat_sync_via_fixed_vps.sh \
  /绝对路径/文章包 --preflight-only
```
