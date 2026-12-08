name: iBot Daily Stock Premarket & Review

on:
  schedule:
    # 北京时间 周一至周五 07:00（UTC 周日至周四 23:00）-> 盘前预测
    - cron: "0 23 * * 0-4"
    # 北京时间 周一至周五 15:15（UTC 周一至周五 07:15）-> 盘后复盘
    - cron: "15 7 * * 1-5"

  # 支持在 GitHub Actions 页面手动触发并选择模式
  workflow_dispatch:
    inputs:
      job_mode:
        description: "运行模式（premarket=盘前预测, review=盘后复盘, auto=按当前北京时间自动判断）"
        required: true
        default: "auto"
        type: choice
        options:
          - auto
          - premarket
          - review

permissions:
  contents: write

# 防止早晚任务或手动触发同时运行导致 git push 冲突
concurrency:
  group: stock-daily-runner
  cancel-in-progress: false

jobs:
  run-stock-bot:
    runs-on: ubuntu-latest
    timeout-minutes: 25

    steps:
      - name: 检出仓库代码
        uses: actions/checkout@v4
        with:
          fetch-depth: 1

      - name: 配置 Python 3.11 环境
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: "pip"

      - name: 安装依赖包
        run: |
          python -m pip install --upgrade pip
          pip install akshare pandas pyarrow openai

      - name: 判断本次任务模式 (premarket / review)
        id: mode
        run: |
          if [ "${{ github.event_name }}" = "schedule" ]; then
            if [ "${{ github.event.schedule }}" = "0 23 * * 0-4" ]; then
              echo "job_mode=premarket" >> "$GITHUB_OUTPUT"
            else
              echo "job_mode=review" >> "$GITHUB_OUTPUT"
            fi
          elif [ "${{ github.event.inputs.job_mode }}" = "premarket" ] || [ "${{ github.event.inputs.job_mode }}" = "review" ]; then
            echo "job_mode=${{ github.event.inputs.job_mode }}" >> "$GITHUB_OUTPUT"
          else
            # 手动选 auto 时交给 stock_daily.py 按北京时间 (<15点盘前, >=15点复盘) 自动判断
            echo "job_mode=" >> "$GITHUB_OUTPUT"
          fi

      - name: 运行 stock_daily.py
        env:
          JOB_MODE: ${{ steps.mode.outputs.job_mode }}
          GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}
          GROQ_MODEL: ${{ secrets.GROQ_MODEL }}
        run: |
          echo "当前执行模式: ${JOB_MODE:-auto}"
          python stock_daily.py

      - name: 提交并推送数据到 main 分支（触发 Cloudflare Pages 更新）
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

          git add stock/
          if git diff --cached --quiet; then
            echo "stock/ 目录无新变更，跳过提交"
            exit 0
          fi

          MODE_TAG="${{ steps.mode.outputs.job_mode }}"
          [ -z "$MODE_TAG" ] && MODE_TAG="auto"
          STAMP=$(TZ='Asia/Shanghai' date +'%Y-%m-%d-%H%M')
          git commit -m "ibot ${MODE_TAG} ${STAMP}"

          # 推送前先拉取远端最新提交防止冲突
          for i in 1 2 3; do
            git pull --rebase origin main && git push origin main && exit 0
            echo "推送重试第 $i 次..."
            sleep 3
          done
          exit 1
