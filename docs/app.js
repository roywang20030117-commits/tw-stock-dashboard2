/* 台股戰情室 — 純靜態前端互動邏輯 (GitHub Pages 版) */
(() => {
    const state = {
        rankingsData: null,
        groupsData: null,
        turnoverData: null,

        // Tab 1: Chips
        chipsMode: 'buy',
        chipsPeriod: '1',
        chipsSearch: '',
        chipsCategory: '',
        chipsSortKey: 'total_buy',
        chipsSortDir: 'desc',

        // Tab 2: Groups
        groupType: 'all',
        groupSearch: '',
        selectedGroup: '__ALL__',
        stockSearch: '',
        stockMarket: '',

        // Tab 3: Turnover
        toSubTab: 'turnover',
        toSearch: '',
        toMarket: '',
        toSortKey: 'turnover_pct',
        toSortDir: 'desc',
    };

    const $ = (id) => document.getElementById(id);

    const escapeHtml = (str) =>
        String(str ?? '').replace(/[&<>"']/g, (m) => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;',
        }[m]));

    const formatDateYYYYMMDD = (s) => {
        if (!s || s.length !== 8) return s || '無資料';
        return `${s.slice(0, 4)}/${s.slice(4, 6)}/${s.slice(6, 8)}`;
    };

    const formatSigned = (val) => {
        const n = Number(val) || 0;
        if (n > 0) return `<span class="positive">+${n.toLocaleString()}</span>`;
        if (n < 0) return `<span class="negative">${n.toLocaleString()}</span>`;
        return `<span class="muted">0</span>`;
    };

    const formatPct = (val) => {
        const n = Number(val) || 0;
        if (n > 0) return `<span class="positive">+${n.toFixed(2)}%</span>`;
        if (n < 0) return `<span class="negative">${n.toFixed(2)}%</span>`;
        return `<span class="muted">0.00%</span>`;
    };

    const yahooUrl = (code, market) => {
        const suffix = market === '上櫃' ? '.TWO' : '.TW';
        return `https://tw.stock.yahoo.com/quote/${encodeURIComponent(code + suffix)}`;
    };

    const stockLinkHtml = (code, name, market) =>
        `<a class="stock-link" href="${yahooUrl(code, market)}" target="_blank" rel="noopener noreferrer">${escapeHtml(name)}<span class="stock-code">(${escapeHtml(code)})</span></a>`;

    const rankBadgeHtml = (idx) => {
        const r = idx + 1;
        const cls = r <= 3 ? `rank-badge rank-${r}` : 'rank-badge';
        return `<span class="${cls}">${r}</span>`;
    };

    // ─────────────────────────── Tab Navigation ──────────────────────────────

    function initMainTabs() {
        const tabs = document.querySelectorAll('.nav-tab');
        const panels = document.querySelectorAll('.tab-panel');
        const activate = (tabKey) => {
            tabs.forEach((t) => {
                const isActive = t.dataset.tab === tabKey;
                t.classList.toggle('active', isActive);
                t.setAttribute('aria-selected', String(isActive));
            });
            panels.forEach((p) => {
                p.classList.toggle('active', p.id === `tab-${tabKey}`);
            });
        };
        tabs.forEach((t) => {
            t.addEventListener('click', () => {
                activate(t.dataset.tab);
                history.replaceState(null, '', `#${t.dataset.tab}`);
            });
        });
        const hash = location.hash.replace('#', '');
        if (['chips', 'groups', 'turnover'].includes(hash)) {
            activate(hash);
        }
    }

    // ─────────────────────────── Load JSON Data ──────────────────────────────

    async function loadAllData() {
        try {
            const [rRes, gRes, tRes] = await Promise.allSettled([
                fetch('./data/rankings.json').then((r) => (r.ok ? r.json() : null)),
                fetch('./data/groups.json').then((r) => (r.ok ? r.json() : null)),
                fetch('./data/turnover.json').then((r) => (r.ok ? r.json() : null)),
            ]);

            state.rankingsData = rRes.status === 'fulfilled' ? rRes.value : null;
            state.groupsData = gRes.status === 'fulfilled' ? gRes.value : null;
            state.turnoverData = tRes.status === 'fulfilled' ? tRes.value : null;

            const chipDate = state.rankingsData?.date ? formatDateYYYYMMDD(state.rankingsData.date) : '無資料';
            $('header-chip-date').textContent = chipDate;
            $('chips-date').textContent = chipDate;

            const toDate = state.turnoverData?.date_display || '待更新';
            $('header-to-date').textContent = toDate;

            const updated =
                state.turnoverData?.updated_at ||
                state.rankingsData?.updated_at ||
                state.groupsData?.updated_at ||
                '-';
            $('footer-updated').textContent = `${updated} (TST)`;

            renderChips();
            renderGroupsSidebar();
            renderGroupsTable();
            renderTurnover();
        } catch (err) {
            console.error('載入資料失敗:', err);
        }
    }

    // ─────────────────────────── TAB 1: 三大法人籌碼 ──────────────────────────────

    function initChipsEvents() {
        document.querySelectorAll('.mode-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.mode-btn').forEach((b) => b.classList.remove('active'));
                btn.classList.add('active');
                state.chipsMode = btn.dataset.mode;
                state.chipsSortKey = 'total_buy';
                state.chipsSortDir = state.chipsMode === 'buy' ? 'desc' : 'asc';
                state.chipsCategory = '';
                renderChips();
            });
        });

        document.querySelectorAll('.period-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.period-btn').forEach((b) => b.classList.remove('active'));
                btn.classList.add('active');
                state.chipsPeriod = btn.dataset.period;
                state.chipsCategory = '';
                renderChips();
            });
        });

        $('chips-search').addEventListener('input', (e) => {
            state.chipsSearch = e.target.value.trim().toLowerCase();
            renderChips();
        });

        $('chips-category-filter').addEventListener('change', (e) => {
            state.chipsCategory = e.target.value;
            renderChips();
        });

        document.querySelectorAll('#chips-table th.sortable').forEach((th) => {
            th.addEventListener('click', () => {
                const key = th.dataset.sort;
                if (state.chipsSortKey === key) {
                    state.chipsSortDir = state.chipsSortDir === 'desc' ? 'asc' : 'desc';
                } else {
                    state.chipsSortKey = key;
                    state.chipsSortDir = key === 'stock_id' || key === 'category' ? 'asc' : 'desc';
                }
                renderChips();
            });
        });
    }

    function renderChips() {
        const body = $('chips-table-body');
        if (!state.rankingsData?.rankings) {
            body.innerHTML = '<tr><td colspan="11" class="empty-cell">尚未找到籌碼資料，請執行資料建置腳本或等待 GitHub Actions 更新。</td></tr>';
            return;
        }

        const bucket = state.rankingsData.rankings[state.chipsPeriod];
        const rawList = bucket?.[state.chipsMode] || [];
        const totalQualified = state.chipsMode === 'buy' ? bucket?.buy_total ?? rawList.length : bucket?.sell_total ?? rawList.length;

        const periodTextMap = { '1': '單日', '3': '近 3 日', '5': '近 5 日', '10': '近 10 日' };
        const pLabel = periodTextMap[state.chipsPeriod] || `${state.chipsPeriod} 日`;
        const mLabel = state.chipsMode === 'buy' ? '合買排行榜 🏆' : '同賣排行榜 📉';
        $('chips-table-title').textContent = `${pLabel}${mLabel}`;
        $('chips-range-text').textContent =
            bucket?.dates_used?.length > 1
                ? `${formatDateYYYYMMDD(bucket.dates_used[bucket.dates_used.length - 1])} ~ ${formatDateYYYYMMDD(bucket.dates_used[0])}`
                : '單日統計';

        $('chips-count').textContent = totalQualified.toLocaleString();
        $('chips-shown-text').textContent = `顯示前 ${rawList.length} 檔`;
        $('chips-top-label').textContent = state.chipsMode === 'buy' ? '合買冠軍' : '同賣冠軍';

        if (rawList.length > 0) {
            const top = rawList[0];
            $('chips-top-name').textContent = `${top.stock_name} (${top.stock_id})`;
            $('chips-top-val').innerHTML = `${formatSigned(top.total_buy)} 張`;
        } else {
            $('chips-top-name').textContent = '-';
            $('chips-top-val').textContent = '-';
        }

        // Populate category dropdown & heatmap from rawList
        const catCounts = new Map();
        const catTotals = new Map();
        rawList.forEach((s) => {
            const c = s.category || '未分類';
            catCounts.set(c, (catCounts.get(c) || 0) + 1);
            catTotals.set(c, (catTotals.get(c) || 0) + Math.abs(Number(s.total_buy) || 0));
        });
        const sortedCats = [...catCounts.entries()].sort((a, b) => b[1] - a[1] || (catTotals.get(b[0]) - catTotals.get(a[0])));

        if (sortedCats.length > 0) {
            $('chips-top-cat').textContent = sortedCats[0][0];
            $('chips-top-cat-count').textContent = `${sortedCats[0][1]} 檔上榜`;
        } else {
            $('chips-top-cat').textContent = '-';
            $('chips-top-cat-count').textContent = '-';
        }

        const select = $('chips-category-filter');
        const prevCat = state.chipsCategory;
        select.innerHTML =
            '<option value="">全部產業／族群</option>' +
            sortedCats
                .map(([c, cnt]) => `<option value="${escapeHtml(c)}">${escapeHtml(c)} (${cnt})</option>`)
                .join('');
        select.value = prevCat;

        // Heatmap bars (Top 8)
        const heatWrap = $('chips-heat-bars');
        const topCats = sortedCats.slice(0, 8);
        const maxCnt = topCats.length ? topCats[0][1] : 1;
        heatWrap.innerHTML = topCats
            .map(([c, cnt]) => {
                const pct = Math.max(8, Math.round((cnt / maxCnt) * 100));
                const activeCls = state.chipsCategory === c ? 'active' : '';
                return `
                    <button type="button" class="heat-item ${activeCls}" data-cat="${escapeHtml(c)}">
                        <div class="heat-item-top">
                            <span class="heat-cat">${escapeHtml(c)}</span>
                            <span class="heat-num">${cnt} 檔 · ${catTotals.get(c).toLocaleString()} 張</span>
                        </div>
                        <div class="heat-track">
                            <div class="heat-fill ${state.chipsMode}" style="width:${pct}%"></div>
                        </div>
                    </button>`;
            })
            .join('');
        heatWrap.querySelectorAll('.heat-item').forEach((el) => {
            el.addEventListener('click', () => {
                const cat = el.dataset.cat;
                state.chipsCategory = state.chipsCategory === cat ? '' : cat;
                $('chips-category-filter').value = state.chipsCategory;
                renderChips();
            });
        });

        // Filter & sort rows
        let rows = rawList.filter((s) => {
            if (state.chipsCategory && (s.category || '未分類') !== state.chipsCategory) return false;
            if (state.chipsSearch) {
                const q = state.chipsSearch;
                return (
                    s.stock_id.toLowerCase().includes(q) ||
                    s.stock_name.toLowerCase().includes(q) ||
                    (s.category || '').toLowerCase().includes(q)
                );
            }
            return true;
        });

        const key = state.chipsSortKey;
        const dir = state.chipsSortDir === 'asc' ? 1 : -1;
        rows = [...rows].sort((a, b) => {
            if (key === 'stock_id' || key === 'category') {
                return String(a[key] || '').localeCompare(String(b[key] || ''), 'zh-Hant') * dir;
            }
            return ((Number(a[key]) || 0) - (Number(b[key]) || 0)) * dir;
        });

        // Update sort arrow indicators
        document.querySelectorAll('#chips-table th.sortable').forEach((th) => {
            th.classList.remove('sort-asc', 'sort-desc');
            if (th.dataset.sort === key) {
                th.classList.add(state.chipsSortDir === 'asc' ? 'sort-asc' : 'sort-desc');
            }
        });

        if (rows.length === 0) {
            body.innerHTML = '<tr><td colspan="11" class="empty-cell">沒有符合篩選條件的標的。</td></tr>';
            return;
        }

        body.innerHTML = rows
            .map((s, idx) => `
                <tr>
                    <td class="col-rank">${rankBadgeHtml(idx)}</td>
                    <td>${stockLinkHtml(s.stock_id, s.stock_name, '上市')}</td>
                    <td><span class="badge">${escapeHtml(s.category || '未分類')}</span></td>
                    <td class="num">${formatSigned(s.foreign_buy)}</td>
                    <td class="num">${formatSigned(s.trust_buy)}</td>
                    <td class="num">${formatSigned(s.dealer_buy)}</td>
                    <td class="num highlight-col">${formatSigned(s.total_buy)}</td>
                    <td class="num">${formatSigned(s.margin_diff)}</td>
                    <td class="num">${(Number(s.margin_balance) || 0).toLocaleString()}</td>
                    <td class="num">${formatSigned(s.short_diff)}</td>
                    <td class="num">${(Number(s.short_balance) || 0).toLocaleString()}</td>
                </tr>
            `)
            .join('');
    }

    // ─────────────────────────── TAB 2: 族群分類瀏覽 ──────────────────────────────

    function initGroupsEvents() {
        document.querySelectorAll('#group-type-pills .pill-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('#group-type-pills .pill-btn').forEach((b) => b.classList.remove('active'));
                btn.classList.add('active');
                state.groupType = btn.dataset.type;
                renderGroupsSidebar();
            });
        });

        $('group-search').addEventListener('input', (e) => {
            state.groupSearch = e.target.value.trim().toLowerCase();
            renderGroupsSidebar();
        });

        $('stock-search').addEventListener('input', (e) => {
            state.stockSearch = e.target.value.trim().toLowerCase();
            renderGroupsTable();
        });

        $('stock-market-filter').addEventListener('change', (e) => {
            state.stockMarket = e.target.value;
            renderGroupsTable();
        });
    }

    function renderGroupsSidebar() {
        const listEl = $('group-list');
        if (!state.groupsData) {
            listEl.innerHTML = '<div class="empty-cell">找不到族群資料。</div>';
            return;
        }

        $('groups-total-groups').textContent = state.groupsData.total_groups.toLocaleString();
        $('groups-total-stocks').textContent = state.groupsData.total_stocks.toLocaleString();

        const groups = state.groupsData.groups.filter((g) => {
            if (state.groupType !== 'all' && g.type !== state.groupType) return false;
            if (state.groupSearch && !g.name.toLowerCase().includes(state.groupSearch)) return false;
            return true;
        });

        const typeLabel = { concept: '概念', custom: '自訂', official: '產業' };
        let html = `
            <button type="button" class="group-item ${state.selectedGroup === '__ALL__' ? 'active' : ''}" data-group="__ALL__">
                <span class="group-item-name">📋 全部上市櫃個股</span>
                <span class="group-item-count">${state.groupsData.total_stocks}</span>
            </button>`;

        html += groups
            .map((g) => {
                const isActive = state.selectedGroup === g.name ? 'active' : '';
                const tag = typeLabel[g.type] || g.type;
                return `
                    <button type="button" class="group-item ${isActive}" data-group="${escapeHtml(g.name)}" title="${escapeHtml(tag)}">
                        <span class="group-item-name">${escapeHtml(g.name)}</span>
                        <span class="group-item-count">${g.count}</span>
                    </button>`;
            })
            .join('');

        listEl.innerHTML = html;
        listEl.querySelectorAll('.group-item').forEach((btn) => {
            btn.addEventListener('click', () => {
                state.selectedGroup = btn.dataset.group;
                renderGroupsSidebar();
                renderGroupsTable();
            });
        });
    }

    function renderGroupsTable() {
        const body = $('groups-table-body');
        if (!state.groupsData) {
            body.innerHTML = '<tr><td colspan="8" class="empty-cell">找不到族群資料。</td></tr>';
            return;
        }

        const stockMap = new Map(state.groupsData.stocks.map((s) => [s.c, s]));
        let rows = [];
        let titleText = '全部上市櫃個股';

        if (state.selectedGroup === '__ALL__') {
            rows = state.groupsData.stocks;
        } else {
            const grp = state.groupsData.groups.find((g) => g.name === state.selectedGroup);
            titleText = grp ? grp.name : state.selectedGroup;
            if (grp) {
                rows = grp.codes.map((c) => stockMap.get(c)).filter(Boolean);
            }
        }

        rows = rows.filter((s) => {
            if (state.stockMarket && s.m !== state.stockMarket) return false;
            if (state.stockSearch) {
                const q = state.stockSearch;
                return (
                    s.c.toLowerCase().includes(q) ||
                    s.n.toLowerCase().includes(q) ||
                    (s.i || '').toLowerCase().includes(q) ||
                    (s.g || []).some((gn) => gn.toLowerCase().includes(q))
                );
            }
            return true;
        });

        $('selected-group-title').textContent = titleText;
        $('groups-active-name').textContent = titleText;
        $('groups-active-count').textContent = `共 ${rows.length} 檔`;

        const truncated = rows.length > 200;
        const displayRows = truncated ? rows.slice(0, 200) : rows;
        $('selected-group-meta').textContent = truncated
            ? `符合 ${rows.length} 檔，預設顯示前 200 檔；請輸入代號／名稱或選擇左側族群縮小範圍。`
            : `共顯示 ${rows.length} 檔標的 · 最新籌碼基準日：${state.rankingsData?.date ? formatDateYYYYMMDD(state.rankingsData.date) : '-'}`;

        if (displayRows.length === 0) {
            body.innerHTML = '<tr><td colspan="8" class="empty-cell">找不到符合條件的個股。</td></tr>';
            return;
        }

        body.innerHTML = displayRows
            .map((s) => {
                const mBadge = s.m === '上市' ? 'badge badge-tse' : 'badge badge-otc';
                const tags = (s.g || []).slice(0, 3).map((g) => `<span class="badge">${escapeHtml(g)}</span>`).join('');
                const extra = (s.g || []).length > 3 ? `<span class="muted" style="font-size:0.74rem">+${s.g.length - 3}</span>` : '';
                const hasInst = typeof s.tot === 'number';
                return `
                    <tr>
                        <td>${stockLinkHtml(s.c, s.n, s.m)}</td>
                        <td><span class="${mBadge}">${escapeHtml(s.m)}</span></td>
                        <td>${escapeHtml(s.i || '-')}</td>
                        <td><div class="tag-list">${tags}${extra || (!tags ? '<span class="muted">-</span>' : '')}</div></td>
                        <td class="num">${hasInst ? formatSigned(s.fb) : '<span class="muted">-</span>'}</td>
                        <td class="num">${hasInst ? formatSigned(s.tb) : '<span class="muted">-</span>'}</td>
                        <td class="num">${hasInst ? formatSigned(s.db) : '<span class="muted">-</span>'}</td>
                        <td class="num highlight-col">${hasInst ? formatSigned(s.tot) : '<span class="muted">-</span>'}</td>
                    </tr>`;
            })
            .join('');
    }

    // ─────────────────────────── TAB 3: 高周轉率 & 量能暴增 ──────────────────────────────

    const TO_CONFIG = {
        turnover: {
            title: '🔥 高周轉率排行',
            defaultSort: 'turnover_pct',
            cols: [
                { key: 'rank', label: '排名', cls: 'col-rank' },
                { key: 'stock_id', label: '股票 (代號)', sortable: true },
                { key: 'market', label: '市場' },
                { key: 'category', label: '產業／族群', sortable: true },
                { key: 'close', label: '收盤價', sortable: true, cls: 'num' },
                { key: 'change_pct', label: '漲跌幅', sortable: true, cls: 'num' },
                { key: 'volume', label: '成交量 (張)', sortable: true, cls: 'num' },
                { key: 'turnover_pct', label: '周轉率 (%)', sortable: true, cls: 'num highlight-col' },
            ],
        },
        vol_surge: {
            title: '📊 成交量暴增排行（對比 5 日均量）',
            defaultSort: 'vol_multiple',
            cols: [
                { key: 'rank', label: '排名', cls: 'col-rank' },
                { key: 'stock_id', label: '股票 (代號)', sortable: true },
                { key: 'market', label: '市場' },
                { key: 'close', label: '收盤價', sortable: true, cls: 'num' },
                { key: 'change_pct', label: '漲跌幅', sortable: true, cls: 'num' },
                { key: 'volume', label: '今日量 (張)', sortable: true, cls: 'num' },
                { key: 'avg_5d_vol', label: '5日均量 (張)', sortable: true, cls: 'num' },
                { key: 'vol_multiple', label: '量增倍數', sortable: true, cls: 'num highlight-col' },
                { key: 'turnover_pct', label: '周轉率 (%)', sortable: true, cls: 'num' },
            ],
        },
        inst_combined: {
            title: '⭐ 法人合買 ＋ 高周轉 / 量暴增強勢股',
            defaultSort: 'inst_total_buy',
            cols: [
                { key: 'rank', label: '排名', cls: 'col-rank' },
                { key: 'stock_id', label: '股票 (代號)', sortable: true },
                { key: 'market', label: '市場' },
                { key: 'close', label: '收盤價', sortable: true, cls: 'num' },
                { key: 'change_pct', label: '漲跌幅', sortable: true, cls: 'num' },
                { key: 'tags', label: '符合條件' },
                { key: 'turnover_pct', label: '周轉率 (%)', sortable: true, cls: 'num' },
                { key: 'vol_multiple', label: '5日量倍數', sortable: true, cls: 'num' },
                { key: 'inst_total_buy', label: '三大合買 (張)', sortable: true, cls: 'num highlight-col' },
            ],
        },
        multi_period: {
            title: '📈 多周期量增比較（10 / 15 / 20 / 60 日均量倍數）',
            defaultSort: 'max_m',
            cols: [
                { key: 'rank', label: '排名', cls: 'col-rank' },
                { key: 'stock_id', label: '股票 (代號)', sortable: true },
                { key: 'market', label: '市場' },
                { key: 'close', label: '收盤價', sortable: true, cls: 'num' },
                { key: 'change_pct', label: '漲跌幅', sortable: true, cls: 'num' },
                { key: 'volume', label: '今日量 (張)', sortable: true, cls: 'num' },
                { key: 'm10', label: '10日倍數', sortable: true, cls: 'num' },
                { key: 'm15', label: '15日倍數', sortable: true, cls: 'num' },
                { key: 'm20', label: '20日倍數', sortable: true, cls: 'num' },
                { key: 'm60', label: '60日倍數', sortable: true, cls: 'num highlight-col' },
            ],
        },
    };

    function initTurnoverEvents() {
        document.querySelectorAll('#to-subtabs .subtab-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('#to-subtabs .subtab-btn').forEach((b) => b.classList.remove('active'));
                btn.classList.add('active');
                state.toSubTab = btn.dataset.sub;
                state.toSortKey = TO_CONFIG[state.toSubTab].defaultSort;
                state.toSortDir = 'desc';
                renderTurnover();
            });
        });

        $('to-search').addEventListener('input', (e) => {
            state.toSearch = e.target.value.trim().toLowerCase();
            renderTurnover();
        });

        $('to-market-filter').addEventListener('change', (e) => {
            state.toMarket = e.target.value;
            renderTurnover();
        });
    }

    const fmtMultiple = (v) => {
        if (v === null || v === undefined || v === '-') return '<span class="muted">-</span>';
        const n = Number(v);
        if (Number.isNaN(n)) return '<span class="muted">-</span>';
        if (n >= 3) return `<span class="positive">${n.toFixed(1)}x</span>`;
        if (n >= 1.8) return `<span class="amber">${n.toFixed(1)}x</span>`;
        return `${n.toFixed(1)}x`;
    };

    function renderTurnover() {
        const data = state.turnoverData;
        const cfg = TO_CONFIG[state.toSubTab];
        $('to-table-title').textContent = cfg.title;

        $('to-date').textContent = data?.date_display || '尚未抓取';
        $('to-market-count').textContent =
            data?.market_count > 0 ? `上市 ${data.twse_count} / 上櫃 ${data.tpex_count} 檔` : '等待首次連線更新';
        $('to-cnt-turnover').textContent = data?.turnover?.length ?? 0;
        $('to-cnt-surge').textContent = data?.vol_surge?.length ?? 0;
        $('to-cnt-inst').textContent = data?.inst_combined?.length ?? 0;

        // Head
        const head = $('to-table-head');
        head.innerHTML =
            '<tr>' +
            cfg.cols
                .map((c) => {
                    const classes = [];
                    if (c.cls) classes.push(c.cls);
                    if (c.sortable) {
                        classes.push('sortable');
                        if (state.toSortKey === c.key) {
                            classes.push(state.toSortDir === 'asc' ? 'sort-asc' : 'sort-desc');
                        }
                    }
                    return `<th class="${classes.join(' ')}" ${c.sortable ? `data-sort="${c.key}"` : ''}>${c.label}</th>`;
                })
                .join('') +
            '</tr>';

        head.querySelectorAll('th.sortable').forEach((th) => {
            th.addEventListener('click', () => {
                const key = th.dataset.sort;
                if (state.toSortKey === key) {
                    state.toSortDir = state.toSortDir === 'desc' ? 'asc' : 'desc';
                } else {
                    state.toSortKey = key;
                    state.toSortDir = key === 'stock_id' || key === 'category' ? 'asc' : 'desc';
                }
                renderTurnover();
            });
        });

        const body = $('to-table-body');
        if (!data || data.status === 'pending') {
            body.innerHTML = `<tr><td colspan="${cfg.cols.length}" class="empty-cell">高周轉率與量能暴增資料尚未抓取。<br>部署到 GitHub 後，GitHub Actions 會在每個交易日收盤後自動執行更新（也可在本機執行 <code>python scripts/build_site_data.py --update-turnover</code>）。</td></tr>`;
            return;
        }

        let rows = (data[state.toSubTab] || []).filter((s) => {
            if (state.toMarket && s.market !== state.toMarket) return false;
            if (state.toSearch) {
                const q = state.toSearch;
                return (
                    s.stock_id.toLowerCase().includes(q) ||
                    s.stock_name.toLowerCase().includes(q) ||
                    (s.category || '').toLowerCase().includes(q)
                );
            }
            return true;
        });

        const key = state.toSortKey;
        const dir = state.toSortDir === 'asc' ? 1 : -1;
        rows = [...rows].sort((a, b) => {
            if (key === 'stock_id' || key === 'category') {
                return String(a[key] || '').localeCompare(String(b[key] || ''), 'zh-Hant') * dir;
            }
            return ((Number(a[key]) || -1) - (Number(b[key]) || -1)) * dir;
        });

        if (rows.length === 0) {
            body.innerHTML = `<tr><td colspan="${cfg.cols.length}" class="empty-cell">目前沒有符合條件的標的。</td></tr>`;
            return;
        }

        body.innerHTML = rows
            .map((s, idx) => {
                const mBadge = `<span class="badge ${s.market === '上市' ? 'badge-tse' : 'badge-otc'}">${escapeHtml(s.market)}</span>`;
                const toVal = s.turnover_pct != null ? `<span class="amber">${Number(s.turnover_pct).toFixed(2)}%</span>` : '<span class="muted">-</span>';
                if (state.toSubTab === 'turnover') {
                    return `<tr>
                        <td class="col-rank">${rankBadgeHtml(idx)}</td>
                        <td>${stockLinkHtml(s.stock_id, s.stock_name, s.market)}</td>
                        <td>${mBadge}</td>
                        <td><span class="badge">${escapeHtml(s.category || '未分類')}</span></td>
                        <td class="num">${Number(s.close).toFixed(2)}</td>
                        <td class="num">${formatPct(s.change_pct)}</td>
                        <td class="num">${Number(s.volume).toLocaleString()}</td>
                        <td class="num highlight-col">${toVal}</td>
                    </tr>`;
                }
                if (state.toSubTab === 'vol_surge') {
                    return `<tr>
                        <td class="col-rank">${rankBadgeHtml(idx)}</td>
                        <td>${stockLinkHtml(s.stock_id, s.stock_name, s.market)}</td>
                        <td>${mBadge}</td>
                        <td class="num">${Number(s.close).toFixed(2)}</td>
                        <td class="num">${formatPct(s.change_pct)}</td>
                        <td class="num">${Number(s.volume).toLocaleString()}</td>
                        <td class="num">${Number(s.avg_5d_vol).toLocaleString()}</td>
                        <td class="num highlight-col">${fmtMultiple(s.vol_multiple)}</td>
                        <td class="num">${toVal}</td>
                    </tr>`;
                }
                if (state.toSubTab === 'inst_combined') {
                    const condTags = [
                        s.in_turnover ? '<span class="badge badge-hot">高周轉</span>' : '',
                        s.in_vol_surge ? '<span class="badge badge-surge">量暴增</span>' : '',
                    ].join(' ');
                    return `<tr>
                        <td class="col-rank">${rankBadgeHtml(idx)}</td>
                        <td>${stockLinkHtml(s.stock_id, s.stock_name, s.market)}</td>
                        <td>${mBadge}</td>
                        <td class="num">${Number(s.close).toFixed(2)}</td>
                        <td class="num">${formatPct(s.change_pct)}</td>
                        <td>${condTags || '<span class="muted">-</span>'}</td>
                        <td class="num">${toVal}</td>
                        <td class="num">${fmtMultiple(s.vol_multiple)}</td>
                        <td class="num highlight-col">${formatSigned(s.inst_total_buy)}</td>
                    </tr>`;
                }
                // multi_period
                return `<tr>
                    <td class="col-rank">${rankBadgeHtml(idx)}</td>
                    <td>${stockLinkHtml(s.stock_id, s.stock_name, s.market)}</td>
                    <td>${mBadge}</td>
                    <td class="num">${Number(s.close).toFixed(2)}</td>
                    <td class="num">${formatPct(s.change_pct)}</td>
                    <td class="num">${Number(s.volume).toLocaleString()}</td>
                    <td class="num">${fmtMultiple(s.m10)}</td>
                    <td class="num">${fmtMultiple(s.m15)}</td>
                    <td class="num">${fmtMultiple(s.m20)}</td>
                    <td class="num highlight-col">${fmtMultiple(s.m60)}</td>
                </tr>`;
            })
            .join('');
    }

    // Boot
    document.addEventListener('DOMContentLoaded', () => {
        initMainTabs();
        initChipsEvents();
        initGroupsEvents();
        initTurnoverEvents();
        loadAllData();
    });
})();
