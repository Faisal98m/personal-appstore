const appShell = document.querySelector(".dashboard-shell");

if (appShell) {
    const bankBaseUrl = appShell.dataset.bankBaseUrl || "/bank";
    const categoryOptions = JSON.parse(appShell.dataset.categoryOptions || "[]");
    const state = {
        page: 1,
        limit: 50,
        search: "",
        account: "",
        direction: "all",
        charts: {},
    };

    const elements = {
        totalIn: document.getElementById("totalIn"),
        totalOut: document.getElementById("totalOut"),
        netValue: document.getElementById("netValue"),
        transactionCount: document.getElementById("transactionCount"),
        accountFilter: document.getElementById("accountFilter"),
        directionFilter: document.getElementById("directionFilter"),
        searchInput: document.getElementById("searchInput"),
        transactionsBody: document.getElementById("transactionsBody"),
        pageInfo: document.getElementById("pageInfo"),
        prevPage: document.getElementById("prevPage"),
        nextPage: document.getElementById("nextPage"),
        recurringList: document.getElementById("recurringList"),
        insightsList: document.getElementById("insightsList"),
        flashHost: document.getElementById("flashHost"),
    };

    const currencyFormatter = new Intl.NumberFormat("en-GB", {
        style: "currency",
        currency: "GBP",
    });

    function bankUrl(path) {
        return `${bankBaseUrl}${path}`;
    }

    function formatCurrency(value) {
        return currencyFormatter.format(Number(value || 0));
    }

    function showFlash(message, level = "warning") {
        if (!elements.flashHost) return;
        const flash = document.createElement("div");
        flash.className = `flash flash-${level}`;
        flash.textContent = message;
        elements.flashHost.prepend(flash);
        window.setTimeout(() => flash.remove(), 4500);
    }

    async function fetchJson(url, options = {}) {
        const response = await fetch(url, options);
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || "Request failed.");
        }
        return data;
    }

    function renderAccounts(accounts) {
        const currentValue = state.account;
        elements.accountFilter.innerHTML = '<option value="">All accounts</option>';
        accounts.forEach((account) => {
            const option = document.createElement("option");
            option.value = account;
            option.textContent = account;
            if (account === currentValue) {
                option.selected = true;
            }
            elements.accountFilter.appendChild(option);
        });
    }

    function renderRecurring(items) {
        elements.recurringList.innerHTML = "";
        if (!items.length) {
            elements.recurringList.innerHTML = '<div class="list-item">No recurring outgoing matches found yet.</div>';
            return;
        }

        items.forEach((item) => {
            const node = document.createElement("div");
            node.className = "list-item";
            node.innerHTML = `
                <strong>${item.description}</strong>
                <span class="mono">${formatCurrency(item.amount)} | ${item.count} occurrences | ${formatCurrency(item.total)} total</span>
            `;
            elements.recurringList.appendChild(node);
        });
    }

    function renderInsights(insights) {
        elements.insightsList.innerHTML = "";
        const blocks = [];

        if (insights.lowest_income_month) {
            blocks.push(`
                <div class="list-item">
                    <strong>Lowest income month</strong>
                    <span class="mono">${insights.lowest_income_month.month} | ${formatCurrency(insights.lowest_income_month.total_in)}</span>
                </div>
            `);
        }

        if (insights.highest_spend_month) {
            blocks.push(`
                <div class="list-item">
                    <strong>Highest spend month</strong>
                    <span class="mono">${insights.highest_spend_month.month} | ${formatCurrency(insights.highest_spend_month.total_out)}</span>
                </div>
            `);
        }

        if (insights.cross_account_duplicates?.length) {
            const merchants = insights.cross_account_duplicates
                .slice(0, 6)
                .map((item) => `${item.merchant} (${item.accounts.join(", ")})`)
                .join("<br>");
            blocks.push(`
                <div class="list-item">
                    <strong>Cross-account duplicate merchants</strong>
                    <span>${merchants}</span>
                </div>
            `);
        }

        elements.insightsList.innerHTML = blocks.join("") || '<div class="list-item">Upload more data to unlock insights.</div>';
    }

    function ensureChart(key, config) {
        if (state.charts[key]) {
            state.charts[key].destroy();
        }
        state.charts[key] = new Chart(document.getElementById(key), config);
    }

    function commonChartOptions(horizontal) {
        return {
            indexAxis: horizontal ? "y" : "x",
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    labels: {
                        color: "#f0efe8",
                        font: { family: "DM Mono" },
                    },
                },
            },
            scales: {
                x: {
                    ticks: {
                        color: "#888782",
                        font: { family: "DM Mono" },
                    },
                    grid: { color: "rgba(255,255,255,0.07)" },
                },
                y: {
                    ticks: {
                        color: "#888782",
                        font: { family: "DM Mono" },
                    },
                    grid: { color: "rgba(255,255,255,0.07)" },
                },
            },
        };
    }

    function renderCharts(summary) {
        ensureChart("monthlyChart", {
            type: "bar",
            data: {
                labels: summary.monthly.map((row) => row.month),
                datasets: [
                    { label: "Income", data: summary.monthly.map((row) => row.in), backgroundColor: "#1D9E75" },
                    { label: "Expenses", data: summary.monthly.map((row) => row.out), backgroundColor: "#D85A30" },
                ],
            },
            options: commonChartOptions(false),
        });

        ensureChart("cumulativeChart", {
            type: "line",
            data: {
                labels: summary.cumulative.map((row) => row.date),
                datasets: [
                    {
                        label: "Running Net",
                        data: summary.cumulative.map((row) => row.total),
                        borderColor: "#1D9E75",
                        backgroundColor: "rgba(29,158,117,0.2)",
                        tension: 0.25,
                    },
                ],
            },
            options: commonChartOptions(false),
        });

        ensureChart("categoryChart", {
            type: "bar",
            data: {
                labels: summary.categories.map((row) => row.category),
                datasets: [{ label: "Spend", data: summary.categories.map((row) => row.total), backgroundColor: "#D85A30" }],
            },
            options: commonChartOptions(true),
        });
    }

    async function loadSummary() {
        const summary = await fetchJson(bankUrl("/api/summary"));
        elements.totalIn.textContent = formatCurrency(summary.total_in);
        elements.totalOut.textContent = formatCurrency(summary.total_out);
        elements.netValue.textContent = formatCurrency(summary.net);
        elements.netValue.classList.toggle("metric-negative", Number(summary.net) < 0);
        elements.transactionCount.textContent = Number(summary.transaction_count).toLocaleString("en-GB");
        renderAccounts(summary.accounts);
        renderRecurring(summary.recurring);
        renderInsights(summary.insights);
        renderCharts(summary);
    }

    function categorySelectHtml(selectedCategory) {
        const options = categoryOptions.map((category) => {
            const selected = category === selectedCategory ? "selected" : "";
            return `<option value="${category}" ${selected}>${category}</option>`;
        });
        return `<select class="category-select" data-role="category">${options.join("")}</select>`;
    }

    function escapeHtml(value) {
        return String(value || "")
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;");
    }

    async function loadTransactions() {
        const params = new URLSearchParams({
            page: state.page,
            limit: state.limit,
            search: state.search,
            account: state.account,
            direction: state.direction,
        });

        const data = await fetchJson(bankUrl(`/api/transactions?${params.toString()}`));
        elements.transactionsBody.innerHTML = "";

        if (!data.items.length) {
            elements.transactionsBody.innerHTML = '<tr><td colspan="7" class="empty-state">No transactions match these filters.</td></tr>';
        } else {
            data.items.forEach((item) => {
                const row = document.createElement("tr");
                row.dataset.id = item.id;
                row.innerHTML = `
                    <td class="mono">${item.date}</td>
                    <td>${escapeHtml(item.description)}</td>
                    <td>${escapeHtml(item.type || "")}</td>
                    <td><span class="account-pill">${escapeHtml(item.account)}</span></td>
                    <td class="${Number(item.value) >= 0 ? "amount-in" : "amount-out"}">${formatCurrency(item.value)}</td>
                    <td>${categorySelectHtml(item.display_category)}</td>
                    <td><textarea class="note-input" data-role="note" placeholder="Add note">${escapeHtml(item.user_note)}</textarea></td>
                `;
                elements.transactionsBody.appendChild(row);
            });
        }

        elements.pageInfo.textContent = data.pages
            ? `Page ${data.page} of ${data.pages} | ${data.total} transaction(s)`
            : "No pages";
        elements.prevPage.disabled = data.page <= 1;
        elements.nextPage.disabled = data.pages === 0 || data.page >= data.pages;
    }

    async function saveRow(row) {
        const payload = {
            id: Number(row.dataset.id),
            user_category: row.querySelector('[data-role="category"]').value,
            user_note: row.querySelector('[data-role="note"]').value,
        };

        await fetchJson(bankUrl("/api/label"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
    }

    function installTableListeners() {
        elements.transactionsBody.addEventListener("change", async (event) => {
            const target = event.target;
            if (target.dataset.role !== "category") return;
            const row = target.closest("tr");
            try {
                await saveRow(row);
                await loadSummary();
                showFlash("Category updated.", "success");
            } catch (error) {
                showFlash(error.message, "error");
            }
        });

        elements.transactionsBody.addEventListener("focusout", async (event) => {
            const target = event.target;
            if (target.dataset.role !== "note") return;
            const row = target.closest("tr");
            try {
                await saveRow(row);
                showFlash("Note saved.", "success");
            } catch (error) {
                showFlash(error.message, "error");
            }
        });
    }

    function installFilters() {
        let searchTimer = null;
        elements.searchInput.addEventListener("input", () => {
            window.clearTimeout(searchTimer);
            searchTimer = window.setTimeout(() => {
                state.search = elements.searchInput.value.trim();
                state.page = 1;
                loadTransactions().catch((error) => showFlash(error.message, "error"));
            }, 250);
        });

        elements.accountFilter.addEventListener("change", () => {
            state.account = elements.accountFilter.value;
            state.page = 1;
            loadTransactions().catch((error) => showFlash(error.message, "error"));
        });

        elements.directionFilter.addEventListener("change", () => {
            state.direction = elements.directionFilter.value;
            state.page = 1;
            loadTransactions().catch((error) => showFlash(error.message, "error"));
        });

        elements.prevPage.addEventListener("click", () => {
            if (state.page > 1) {
                state.page -= 1;
                loadTransactions().catch((error) => showFlash(error.message, "error"));
            }
        });

        elements.nextPage.addEventListener("click", () => {
            state.page += 1;
            loadTransactions().catch((error) => showFlash(error.message, "error"));
        });
    }

    async function bootstrap() {
        try {
            installTableListeners();
            installFilters();
            await loadSummary();
            await loadTransactions();
        } catch (error) {
            showFlash(error.message, "error");
        }
    }

    bootstrap();
}
