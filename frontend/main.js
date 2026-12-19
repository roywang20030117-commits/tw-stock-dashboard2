document.addEventListener('DOMContentLoaded', () => {
    const updateBtn = document.getElementById('update-btn');
    const currentDateEl = document.getElementById('current-date');
    const stockCountEl = document.getElementById('stock-count');
    const tableBody = document.getElementById('table-body');
    const loadingEl = document.getElementById('loading-indicator');
    const tableTitle = document.getElementById('table-title');
    const periodBtns = document.querySelectorAll('.period-btn');
    const modeBtns = document.querySelectorAll('.mode-btn');

    let currentPeriod = 1;
    let currentMode = 'buy';
    
    // UI Helpers
    const updateTitle = () => {
        const periodText = Array.from(periodBtns).find(b => b.classList.contains('active')).textContent;
        const modeText = currentMode === 'buy' ? '合買排行榜 🏆' : '同賣排行榜 📉';
        // e.g. "近 3 天合買排行榜" or "單日排榜同賣排行榜"
        // Let's make it cleaner
        const cleanPeriodText = periodText.replace('排榜', '');
        tableTitle.textContent = cleanPeriodText + modeText;
    };

    // Fetch and display rankings on load
    fetchRankings(currentPeriod, currentMode);
    updateTitle();

    // Event listener for mode buttons
    modeBtns.forEach(btn => {
        btn.addEventListener('click', (e) => {
            modeBtns.forEach(b => b.classList.remove('active'));
            const target = e.currentTarget;
            target.classList.add('active');
            
            currentMode = target.getAttribute('data-mode');
            updateTitle();
            fetchRankings(currentPeriod, currentMode);
        });
    });

    // Event listener for period buttons
    periodBtns.forEach(btn => {
        btn.addEventListener('click', (e) => {
            periodBtns.forEach(b => b.classList.remove('active'));
            const target = e.currentTarget;
            target.classList.add('active');
            
            currentPeriod = parseInt(target.getAttribute('data-period'));
            updateTitle();
            fetchRankings(currentPeriod, currentMode);
        });
    });

    // Event listener for update button
    updateBtn.addEventListener('click', async () => {
        const originalText = updateBtn.innerHTML;
        updateBtn.innerHTML = '<span class="btn-icon">⏳</span> 更新與回補中...';
        updateBtn.disabled = true;
        loadingEl.classList.remove('hidden');

        try {
            const res = await fetch('/api/update');
            const data = await res.json();
            
            // Wait to let backend fetch data and backfill 10 days
            setTimeout(() => {
                fetchRankings(currentPeriod, currentMode);
                updateBtn.innerHTML = originalText;
                updateBtn.disabled = false;
                loadingEl.classList.add('hidden');
                
                alert('已發送更新與回補請求。多日分析資料將在背景慢慢補齊！');
            }, 3000);

        } catch (error) {
            console.error('Error triggering update:', error);
            updateBtn.innerHTML = originalText;
            updateBtn.disabled = false;
            loadingEl.classList.add('hidden');
            alert('更新請求失敗，請檢查伺服器狀態。');
        }
    });

    async function fetchRankings(period, mode) {
        try {
            loadingEl.classList.remove('hidden');
            const res = await fetch(`/api/rankings?period=${period}&mode=${mode}`);
            const data = await res.json();
            
            loadingEl.classList.add('hidden');
            
            if (data.date) {
                // Format YYYYMMDD to YYYY/MM/DD
                const formattedDate = data.date.slice(0,4) + '/' + data.date.slice(4,6) + '/' + data.date.slice(6,8);
                currentDateEl.textContent = formattedDate;
            } else {
                currentDateEl.textContent = '無資料';
            }

            renderTable(data.data);

        } catch (error) {
            console.error('Failed to fetch rankings:', error);
            loadingEl.classList.add('hidden');
            tableBody.innerHTML = '<tr><td colspan="6" style="text-align: center; color: #ff6b6b">無法載入資料，請確認後端伺服器是否運行中。</td></tr>';
        }
    }

    function renderTable(dataArray) {
        tableBody.innerHTML = '';
        
        if (!dataArray || dataArray.length === 0) {
            stockCountEl.textContent = '0';
            const actionText = currentMode === 'buy' ? '合買' : '同賣';
            tableBody.innerHTML = `<tr><td colspan="11" style="text-align: center; color: var(--text-secondary)">此區間無符合「三大法人累積${actionText}」之股票，或歷史資料回補尚未完成。</td></tr>`;
            return;
        }

        stockCountEl.textContent = dataArray.length;

        dataArray.forEach((stock, index) => {
            const rank = index + 1;
            let rankClass = 'rank-badge';
            if (rank <= 3) {
                rankClass += ` rank-${rank}`;
            }

            const formatVal = (val) => {
                if(val > 0) return `<span class="positive">+${val.toLocaleString()}</span>`;
                if(val < 0) return `<span class="negative">${val.toLocaleString()}</span>`;
                return `<span>0</span>`;
            };

            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td><span class="${rankClass}">${rank}</span></td>
                <td><strong>${stock.stock_name}</strong> <span style="color: var(--text-secondary); font-size: 0.8rem">(${stock.stock_id})</span></td>
                <td><span class="category-badge">${stock.category || '未分類'}</span></td>
                <td>${formatVal(stock.foreign_buy)}</td>
                <td>${formatVal(stock.trust_buy)}</td>
                <td>${formatVal(stock.dealer_buy)}</td>
                <td class="highlight-col">${formatVal(stock.total_buy)}</td>
                <td>${formatVal(stock.margin_diff)}</td>
                <td>${stock.margin_balance.toLocaleString()}</td>
                <td>${formatVal(stock.short_diff)}</td>
                <td>${stock.short_balance.toLocaleString()}</td>
            `;
            tableBody.appendChild(tr);
        });
    }
});
