// ==================== DASHBOARD PÚBLICO ====================
// Mostra preço em tempo real e gráfico. Alertas são gerenciados via Telegram Bot.

let priceChart = null;

function formatCurrency(value) {
    if (!value || isNaN(value)) return "--";
    return new Intl.NumberFormat("pt-BR", {
        style: "currency",
        currency: "BRL",
        minimumFractionDigits: 2,
    }).format(value);
}

// ==================== FETCH STATUS ====================
async function fetchStatus() {
    try {
        const resp = await fetch("/api/status");
        const data = await resp.json();
        updateDashboard(data);
    } catch (e) {
        console.error("Erro:", e);
    }
}

function updateDashboard(data) {
    // Preco principal
    document.getElementById("currentPrice").textContent = formatCurrency(data.current_price);

    // Variacao 24h
    const changeEl = document.getElementById("priceChange24h");
    const change = data.price_change_24h || 0;
    changeEl.textContent = `${change >= 0 ? "+" : ""}${change.toFixed(2)}% nas ultimas 24h`;
    changeEl.className = `price-change ${change >= 0 ? "positive" : "negative"}`;

    // Card de variacao
    const change24hEl = document.getElementById("change24h");
    change24hEl.textContent = `${change >= 0 ? "+" : ""}${change.toFixed(2)}%`;
    change24hEl.style.color = change >= 0 ? "var(--green)" : "var(--red)";

    // Total de usuarios
    const totalUsers = data.total_users || 0;
    document.getElementById("totalUsers").textContent = totalUsers;
    document.getElementById("usersCount").textContent = totalUsers > 0
        ? `${totalUsers} usuario${totalUsers !== 1 ? "s" : ""} ativo${totalUsers !== 1 ? "s" : ""}`
        : "";

    // Status
    const dot = document.getElementById("statusDot");
    const updateEl = document.getElementById("lastUpdate");
    if (data.error) {
        dot.className = "status-dot error";
        updateEl.textContent = data.error;
    } else if (data.last_update) {
        dot.className = "status-dot";
        const d = new Date(data.last_update);
        updateEl.textContent = `Atualizado ${d.toLocaleTimeString("pt-BR")}`;
    }
}

// ==================== GRAFICO ====================
async function fetchHistory() {
    try {
        const resp = await fetch("/api/history");
        const data = await resp.json();
        updateChart(data);
    } catch (e) {
        console.error("Erro historico:", e);
    }
}

function updateChart(history) {
    const ctx = document.getElementById("priceChart").getContext("2d");

    const labels = history.map(h => {
        const d = new Date(h.time);
        return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
    });
    const prices = history.map(h => h.price);

    if (priceChart) {
        priceChart.data.labels = labels;
        priceChart.data.datasets[0].data = prices;
        priceChart.update("none");
        return;
    }

    if (prices.length === 0) return;

    const gradient = ctx.createLinearGradient(0, 0, 0, 300);
    gradient.addColorStop(0, "rgba(247, 147, 26, 0.3)");
    gradient.addColorStop(1, "rgba(247, 147, 26, 0)");

    priceChart = new Chart(ctx, {
        type: "line",
        data: {
            labels: labels,
            datasets: [{
                label: "BTC",
                data: prices,
                borderColor: "#f7931a",
                backgroundColor: gradient,
                borderWidth: 2,
                fill: true,
                tension: 0.3,
                pointRadius: 0,
                pointHitRadius: 10,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: "#161b22",
                    borderColor: "#30363d",
                    borderWidth: 1,
                    titleColor: "#8b949e",
                    bodyColor: "#e6edf3",
                    callbacks: {
                        label: function(ctx) {
                            return ` R$ ${ctx.parsed.y.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`;
                        }
                    }
                }
            },
            scales: {
                x: {
                    ticks: { color: "#8b949e", maxTicksLimit: 12 },
                    grid: { color: "rgba(48, 54, 61, 0.5)" },
                },
                y: {
                    ticks: {
                        color: "#8b949e",
                        callback: function(val) {
                            return "R$ " + val.toLocaleString("pt-BR");
                        }
                    },
                    grid: { color: "rgba(48, 54, 61, 0.5)" },
                }
            },
            interaction: {
                intersect: false,
                mode: "index",
            }
        }
    });
}

// ==================== INIT ====================
function init() {
    fetchStatus();
    fetchHistory();

    // Atualizar a cada 30 segundos
    setInterval(() => {
        fetchStatus();
        fetchHistory();
    }, 30000);
}

document.addEventListener("DOMContentLoaded", init);
