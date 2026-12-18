(() => {
  if (window.__GUANLAN_QUOTE_MODAL_LOADED__) return
  window.__GUANLAN_QUOTE_MODAL_LOADED__ = true

  const STYLE_ID = 'guanlan-quote-modal-style'
  const MODAL_ID = 'guanlan-quote-modal-root'

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return
    const style = document.createElement('style')
    style.id = STYLE_ID
    style.textContent = `
      #${MODAL_ID} {
        position: fixed;
        inset: 0;
        z-index: 99999;
        display: none;
        align-items: center;
        justify-content: center;
        padding: 16px;
        background: rgba(4, 6, 11, 0.74);
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif;
      }
      #${MODAL_ID}.is-open {
        display: flex;
      }
      .gl-qm-panel {
        width: 100%;
        max-width: 640px;
        border-radius: 20px;
        background: #101520;
        border: 1px solid rgba(255, 255, 255, 0.12);
        box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
        padding: 18px 20px;
        color: #f3f5f8;
      }
      .gl-qm-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 12px;
        padding-bottom: 12px;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
      }
      .gl-qm-title {
        margin: 0;
        font-size: 16px;
        font-weight: 600;
      }
      .gl-qm-code {
        margin-left: 8px;
        font-size: 12px;
        color: #8c95a8;
        font-variant-numeric: tabular-nums;
      }
      .gl-qm-sub {
        margin: 4px 0 0;
        font-size: 12px;
        color: #9aa4b8;
        font-variant-numeric: tabular-nums;
      }
      .gl-qm-close {
        padding: 5px 11px;
        border-radius: 10px;
        border: 1px solid rgba(255, 255, 255, 0.12);
        background: rgba(255, 255, 255, 0.04);
        color: #dce2ee;
        font-size: 12px;
        cursor: pointer;
      }
      .gl-qm-close:hover {
        background: rgba(255, 255, 255, 0.1);
      }
      .gl-qm-tabs {
        display: flex;
        gap: 8px;
        margin-top: 12px;
      }
      .gl-qm-tab {
        padding: 5px 12px;
        border-radius: 999px;
        border: 1px solid rgba(255, 255, 255, 0.09);
        background: rgba(255, 255, 255, 0.025);
        color: #9aa4b8;
        font-size: 12px;
        cursor: pointer;
      }
      .gl-qm-tab.is-active {
        background: rgba(79, 140, 255, 0.18);
        border-color: rgba(79, 140, 255, 0.48);
        color: #eff5ff;
      }
      .gl-qm-chart-wrap {
        margin-top: 12px;
        border-radius: 14px;
        background: rgba(255, 255, 255, 0.02);
        border: 1px solid rgba(255, 255, 255, 0.07);
        padding: 12px;
        min-height: 220px;
        display: flex;
        flex-direction: column;
        justify-content: center;
      }
      .gl-qm-img {
        width: 100%;
        max-height: 280px;
        object-fit: contain;
        border-radius: 10px;
        display: block;
      }
      .gl-qm-tip {
        margin-top: 10px;
        font-size: 11.5px;
        color: #7d8699;
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        gap: 8px;
        font-variant-numeric: tabular-nums;
      }
    `
    document.head.appendChild(style)
  }

  function normalizeSymbol(raw) {
    const s = String(raw || '').trim().toLowerCase()
    if (/^(sh|sz|bj)\d{6}$/.test(s)) return s
    const digits = s.match(/\d{6}/)
    if (!digits) return s
    const code6 = digits[0]
    if (code6.startsWith('6') || code6.startsWith('9')) return `sh${code6}`
    if (code6.startsWith('8') || code6.startsWith('4')) return `bj${code6}`
    return `sz${code6}`
  }

  function buildChartUrl(symbol, period) {
    const t = Date.now()
    if (period === 'daily') {
      return `https://image.sinajs.cn/newchart/daily/n/${symbol}.gif?_=${t}`
    }
    if (period === 'weekly') {
      return `https://image.sinajs.cn/newchart/weekly/n/${symbol}.gif?_=${t}`
    }
    return `https://image.sinajs.cn/newchart/min/n/${symbol}.gif?_=${t}`
  }

  let currentStock = null
  let currentPeriod = 'min'

  function ensureModal() {
    injectStyles()
    let root = document.getElementById(MODAL_ID)
    if (root) return root

    root = document.createElement('div')
    root.id = MODAL_ID
    root.setAttribute('role', 'dialog')
    root.setAttribute('aria-modal', 'true')
    root.innerHTML = `
      <div class="gl-qm-panel">
        <div class="gl-qm-head">
          <div>
            <div style="display:flex;align-items:baseline;">
              <h3 class="gl-qm-title" id="gl-qm-name">股票行情</h3>
              <span class="gl-qm-code" id="gl-qm-code"></span>
            </div>
            <p class="gl-qm-sub" id="gl-qm-meta"></p>
          </div>
          <button type="button" class="gl-qm-close" id="gl-qm-close-btn">关闭</button>
        </div>

        <div class="gl-qm-tabs" id="gl-qm-tabs">
          <button type="button" class="gl-qm-tab is-active" data-period="min">分时图</button>
          <button type="button" class="gl-qm-tab" data-period="daily">日 K 线</button>
          <button type="button" class="gl-qm-tab" data-period="weekly">周 K 线</button>
        </div>

        <div class="gl-qm-chart-wrap" id="gl-qm-chart-wrap">
          <img class="gl-qm-img" id="gl-qm-img" alt="个股走势图" />
        </div>

        <div class="gl-qm-tip" id="gl-qm-tip"></div>
      </div>
    `

    root.addEventListener('click', (e) => {
      if (e.target === root) closeModal()
    })
    root.querySelector('#gl-qm-close-btn').addEventListener('click', closeModal)
    root.querySelector('#gl-qm-tabs').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-period]')
      if (!btn) return
      currentPeriod = btn.getAttribute('data-period') || 'min'
      renderPeriod()
    })

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && root.classList.contains('is-open')) {
        closeModal()
      }
    })

    document.body.appendChild(root)
    return root
  }

  function renderPeriod() {
    if (!currentStock) return
    const root = ensureModal()
    const tabs = root.querySelectorAll('.gl-qm-tab')
    tabs.forEach((el) => {
      el.classList.toggle('is-active', el.getAttribute('data-period') === currentPeriod)
    })

    const sym = normalizeSymbol(currentStock.code)
    const img = root.querySelector('#gl-qm-img')
    img.style.display = 'block'
    img.src = buildChartUrl(sym, currentPeriod)
    img.onerror = () => {
      img.style.display = 'none'
    }

    const parts = []
    if (
      currentStock.price !== undefined &&
      currentStock.price !== null &&
      Number.isFinite(Number(currentStock.price)) &&
      Number(currentStock.price) > 0
    ) {
      parts.push(`现价 ¥${Number(currentStock.price).toFixed(2)}`)
    }
    if (currentStock.pct) {
      parts.push(`涨跌 ${currentStock.pct}`)
    }
    if (currentStock.stopLoss) {
      parts.push(`止损 ${currentStock.stopLoss}`)
    }
    if (currentStock.takeProfit) {
      parts.push(`止盈 ${currentStock.takeProfit}`)
    }
    root.querySelector('#gl-qm-tip').innerHTML = `
      <span>${parts.join(' · ') || '实时行情走势'}</span>
      <span>按 ESC 或点击空白处关闭</span>
    `
  }

  function openModal(stockInfo = {}) {
    currentStock = { ...stockInfo }
    currentPeriod = 'min'
    const root = ensureModal()
    root.querySelector('#gl-qm-name').textContent = stockInfo.name || '个股行情'
    root.querySelector('#gl-qm-code').textContent = normalizeSymbol(stockInfo.code || '').toUpperCase()
    root.querySelector('#gl-qm-meta').textContent = stockInfo.subtitle || '点击周期标签切换分时 / 日K / 周K'
    renderPeriod()
    root.classList.add('is-open')
  }

  function closeModal() {
    const root = document.getElementById(MODAL_ID)
    if (root) root.classList.remove('is-open')
  }

  window.openStockQuoteModal = openModal
  window.closeStockQuoteModal = closeModal
  window.addEventListener('guanlan:open-quote', (ev) => {
    if (ev?.detail) openModal(ev.detail)
  })
})()