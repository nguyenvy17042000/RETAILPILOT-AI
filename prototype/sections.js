"use strict";

const screens = {
  audit: "sources", forecastQuery: "", onlyPlan: false, risk: "expected",
  a: "base", b: "shock", messages: [], draft: null, upload: null, uploadSequence: 0,
};
const roles = ["Lịch sử bán hàng", "Tồn kho", "Điều kiện nhập hàng"];

function pageHead(title, description, action = "") {
  return `<div class="page-head"><div><h1>${title}</h1><p>${description}</p></div>${action}</div>${context()}`;
}

function actionButton(command, label, type = "") {
  return `<button class="button ${type}" type="button" data-section="${command}">${label}</button>`;
}

function demoFileUrl(name) {
  return "../../outputs/retailpilot-kiotviet-demo-chuan/" + encodeURIComponent(name);
}

function dataPage() {
  const r = data.reconciliation;
  const s = data.summary;
  const tabs = [["sources", "Tệp dữ liệu"], ["issues", "Ngoại lệ đối chiếu"], ["units", "Đơn vị tính"]];
  return pageHead("Dữ liệu", "Kiểm tra hóa đơn, số tồn và điều kiện mua trước khi lập kế hoạch.") +
    `<section class="card budget-strip static-strip" aria-label="Kết quả đối chiếu">
      ${[["Dòng bán hợp lệ", s.valid_rows], ["Mã có tồn khớp", r.inventory], ["Mã có điều kiện mua", r.terms], ["Mã đủ dữ liệu", r.ready]]
        .map(([label, value]) => `<div class="budget-item"><span>${label}</span><strong>${fmt.format(value)}</strong></div>`).join("")}
    </section>
    <section class="card table-card">
      <div class="card-head"><div><h2>Bộ dữ liệu KiotViet</h2><p>Bán hàng từ ${toDate(s.date_min)} đến ${toDate(s.date_max)}.</p></div>${tag("Đang dùng demo", "blue")}</div>
      <div class="section-tabs" role="group" aria-label="Mục đối chiếu">${tabs.map(([key, label]) =>
        `<button type="button" class="filter-button" data-section="audit-tab" data-value="${key}" aria-pressed="${screens.audit === key}">${label}</button>`).join("")}</div>
      <div id="audit-body">${auditBody()}</div>
    </section>`;
}

function auditBody() {
  if (screens.audit === "units") {
    return `<div class="section-body"><p class="muted">${Object.keys(data.conflicts).length} mã có đơn vị tính cần đối chiếu trước khi dùng cho dự báo.</p>
      <ul class="conflicts">${Object.entries(data.conflicts).map(([sku, units]) =>
        `<li><strong>${esc(sku)}</strong><span>${esc(units.map(unit => unit === "—" ? "Chưa rõ" : unit).join(" / "))}</span></li>`).join("")}</ul></div>`;
  }
  if (screens.audit === "issues") {
    const rows = data.reconciliation.issues;
    return `<div class="section-body"><p class="muted">${fmt.format(data.summary.exceptions_total)} dòng ngoại lệ giao dịch · ${rows.length} mục đối chiếu giữa các tệp.</p>${rows.length ?
      `<ul class="file-list issue-list">${rows.map(issue => `<li><strong>${esc(issue["Mã hàng"] || "Thông tin tệp")}</strong>
        <div>${esc(issue["Cần xử lý"])}</div><small>${esc(issue.File)}${issue.Dòng ? " · Dòng " + esc(issue.Dòng) : ""}</small></li>`).join("")}</ul>` :
      '<p class="notice green">Bộ demo hiện không có mục đối chiếu giữa các tệp.</p>'}</div>`;
  }
  return `<div class="section-body"><ul class="file-list demo-files">${data.files.map((name, i) =>
    `<li><span class="context-icon">${icon("clipboard")}</span><div><strong>${roles[i]}</strong><small>${esc(name)}</small></div>
    <a class="text-link" href="${demoFileUrl(name)}" download aria-label="Tải ${roles[i]}">Tải tệp</a></li>`).join("")}</ul>
    <form id="demo-import" class="import-box">
      <div><h3>Thử tải tệp lên</h3><p>Chọn đủ ba tệp XLSX demo ở trên để thử bước xác minh tệp trên trình duyệt.</p></div>
      <label class="field"><span>Ba tệp KiotViet demo</span><span class="upload-field">
        <span class="upload-label">Chọn tệp</span><span id="file-selection">Chưa chọn tệp</span>
        <input type="file" id="demo-files" aria-label="Ba tệp KiotViet demo" accept=".xlsx" multiple required>
      </span></label>
      <button class="button button-primary" type="submit">Kiểm tra tệp</button>
      <p role="status" id="import-status" class="${screens.upload ? "notice " + screens.upload.color : ""}">${esc(screens.upload?.message || "")}</p>
    </form></div>`;
}

async function verifyDemoFiles(input) {
  const sequence = ++screens.uploadSequence;
  const files = [...input.files];
  const status = document.querySelector("#import-status");
  function report(color, message) {
    if (sequence !== screens.uploadSequence) return;
    screens.upload = { color, message };
    if (status.isConnected) {
      status.className = "notice " + color;
      status.textContent = message;
    }
  }
  if (files.length !== data.files.length) {
    report("amber", "Hãy chọn đủ 3 tệp demo.");
    return;
  }
  if (!window.crypto?.subtle) {
    report("amber", "Mở bản mẫu từ địa chỉ localhost để kiểm tra chữ ký tệp.");
    return;
  }
  report("blue", "Đang xác minh các tệp đã chọn…");
  try {
    const digests = await Promise.all(files.map(async file => {
      const bytes = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
      return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join("");
    }));
    const expected = Object.values(data.fileDigests);
    if (new Set(digests).size !== expected.length || !expected.every(digest => digests.includes(digest))) {
      report("red", "Các tệp chưa khớp bộ demo. Hãy tải đúng ba tệp mẫu và chọn lại.");
      return;
    }
    report("green", "Đã xác minh đủ 3 tệp. Bộ dữ liệu demo sẵn sàng để xem dự báo và phương án nhập.");
  } catch {
    report("red", "Không đọc được tệp. Hãy thử chọn lại các tệp mẫu.");
  }
}

const risks = [["conservative", "Thấp"], ["expected", "Trung tâm"], ["optimistic", "Cao"]];
const sourceLabel = row => row.selected_source === "AI" ? "AI" : "Cơ sở";

function forecastPage() {
  const f = data.forecast;
  const ai = f.rows.filter(row => row.selected_source === "AI").length;
  return pageHead("Dự báo", "Đối chiếu ba kịch bản nhu cầu và xem căn cứ theo từng mã hàng.",
    '<a class="button" href="#ke-hoach">Mở kế hoạch nhập hàng</a>') +
    `<section class="card forecast-summary" aria-label="Tóm tắt dự báo">
      <div><small>Dữ liệu bán đến</small><strong>${toDate(f.cutoff)}</strong></div>
      <div><small>Kiểm định</small><strong>${f.evaluationMonths.map(month => month.split("-").reverse().join("/")).at(0)} – ${f.evaluationMonths.map(month => month.split("-").reverse().join("/")).at(-1)}</strong></div>
      <div><small>Nguồn chọn theo mã</small><strong>${ai} AI · ${f.rows.length - ai} cơ sở</strong></div>
    </section>
    <section class="card table-card"><div class="card-head"><div><h2>Nhu cầu trọn tháng</h2><p>Chọn một mức để nhấn cột tương ứng và mở chi tiết SKU để xem lịch sử.</p></div>${tag("Kỳ chưa đủ", "amber")}</div>
      <div class="table-tools"><div class="filters" role="group" aria-label="Chọn mức nhu cầu">${risks.map(([key, label]) =>
        `<button class="filter-button" type="button" data-section="risk" data-value="${key}" aria-pressed="${screens.risk === key}">${label}</button>`).join("")}</div>
        <label class="review-check"><input id="plan-scope" type="checkbox" ${screens.onlyPlan ? "checked" : ""}>Chỉ mã trong kế hoạch</label>
        <label class="search">${icon("search")}<span class="sr-only">Tìm SKU dự báo</span><input id="forecast-search" value="${esc(screens.forecastQuery)}" type="search" placeholder="Tìm SKU dự báo"></label></div>
      <div class="table-scroll section-scroll" role="region" aria-label="Bảng dự báo" tabindex="0"><table class="compact-table" aria-label="Dự báo theo SKU"><thead><tr>
        <th scope="col">Sản phẩm / SKU</th><th scope="col">Nguồn</th>${risks.map(([key, label]) => `<th scope="col" class="num" data-risk-col="${key}">${label}</th>`).join("")}
        <th scope="col" class="num">Đã bán</th></tr></thead><tbody id="forecast-rows"></tbody></table></div>
      <div class="table-foot"><span id="forecast-count" role="status"></span><span>Đơn vị theo từng SKU</span></div>
    </section>`;
}

function renderForecastRows() {
  const query = screens.forecastQuery.trim().toLocaleLowerCase("vi");
  const planSkus = new Set(data.lines.map(row => row.sku));
  const rows = data.forecast.rows.filter(row => (!screens.onlyPlan || planSkus.has(row.sku)) &&
    `${row.sku} ${row.product_name}`.toLocaleLowerCase("vi").includes(query));
  for (const col of main.querySelectorAll("[data-risk-col]")) col.classList.toggle("risk-picked", col.dataset.riskCol === screens.risk);
  document.querySelector("#forecast-rows").innerHTML = rows.map(row => `<tr><td class="name-cell">
    <button class="sku-button" type="button" data-section="forecast-detail" data-value="${esc(row.sku)}">${esc(row.product_name)}<small>${esc(row.sku)}</small></button></td>
    <td>${tag(sourceLabel(row), row.selected_source === "AI" ? "blue" : "green")}</td>
    ${risks.map(([key]) => `<td class="num ${key === screens.risk ? "risk-picked" : ""}">${fmt.format(row["demand_" + key])}</td>`).join("")}
    <td class="num">${fmt.format(row.partial_month_actual)}</td></tr>`).join("") ||
    '<tr><td colspan="6" class="empty">Không có mã phù hợp với bộ lọc.</td></tr>';
  document.querySelector("#forecast-count").textContent = `${rows.length} / ${data.forecast.rows.length} SKU`;
}

function showForecast(sku) {
  const row = data.forecast.rows.find(item => item.sku === sku);
  const history = data.forecast.history.filter(item => item.sku === sku);
  const max = Math.max(1, ...history.map(item => item.quantity));
  const percent = n => n === null ? "Chưa có" : decimal.format(n) + "%";
  openDetail("Dự báo · " + sku, row.product_name,
    facts([["Nguồn", sourceLabel(row)], ["Mô hình", row.selected_model],
      ["Tháng có giao dịch", row.active_complete_months],
      ["Thấp / Trung tâm / Cao", risks.map(([key]) => fmt.format(row["demand_" + key])).join(" / ")],
      ["Sai số WAPE AI / cơ sở", percent(row.ml_wape_pct) + " / " + percent(row.base_wape_pct)]]) +
    `<div class="notice blue">${esc(row.explanation_vi)}</div><h3>Lịch sử bán theo tháng</h3>
    <ul class="history-list">${history.map(item => `<li><span>T${Number(item.year_month.slice(5))}</span>
      <span class="history-track" aria-hidden="true"><i style="width:${100 * item.quantity / max}%"></i></span><strong>${fmt.format(item.quantity)}</strong></li>`).join("")}</ul>
    ${data.lines.some(item => item.sku === sku) ? `<a class="text-link" href="#ke-hoach" data-close-detail data-plan-sku="${esc(sku)}">Xem mã trong kế hoạch</a>` : ""}`);
}

function scenarioOptions(selected) {
  return Object.entries(data.scenarios).map(([key, scenario]) =>
    `<option value="${key}" ${selected === key ? "selected" : ""}>${esc(scenario.name)}</option>`).join("");
}

function comparePage() {
  return pageHead("Mô phỏng A/B", "So sánh phương án trên cùng bộ dữ liệu và kỳ lập kế hoạch.",
    actionButton("copy-scenario", "Sao chép A sang B")) +
    `<section class="scenario-grid" aria-label="Các kịch bản">
      ${[["a", "Kịch bản A", "Cơ sở đối chiếu"], ["b", "Kịch bản B", "Phương án thay đổi"]].map(([key, label, note]) =>
        `<article class="card scenario-card scenario-${key}"><div class="card-head"><div><h2>${label}</h2><p>${note}</p></div></div>
        <div class="section-body"><label class="field"><span>Phương án ${key.toUpperCase()}</span><select id="scenario-${key}">${scenarioOptions(screens[key])}</select></label></div></article>`).join("")}
    </section><p class="muted compact-note">Kết quả của từng phương án được tính sẵn từ bộ giải RetailPilot.</p>
    <div id="scenario-comparison">${comparisonResult()}</div>`;
}

function comparisonResult() {
  const a = data.scenarios[screens.a];
  const b = data.scenarios[screens.b];
  const signed = (value, formatter) => value > 0 ? "+" + formatter(value) : value < 0 ? "−" + formatter(Math.abs(value)) : formatter(0);
  const metrics = [["Ngân sách", "budget", money], ["Vốn nhập", "purchase_cost", money],
    ["Lãi gộp mô phỏng", "gross_profit", money], ["Số lượng nhập", "total_buy", fmt.format],
    ["Số lượng còn thiếu", "total_unmet", fmt.format]];
  const bRows = new Map(b.lines.map(row => [row.sku, row]));
  return `<section class="card table-card"><div class="card-head"><div><h2>Kết quả so sánh</h2><p>Chênh lệch tính theo B trừ A.</p></div><span class="sr-only" role="status">Đã cập nhật kết quả A/B</span></div>
    <div class="scenario-notes"><p><strong>A</strong> ${esc(a.note)}</p><p><strong>B</strong> ${esc(b.note)}</p></div>
    <div class="table-scroll section-scroll" role="region" aria-label="Tóm tắt so sánh" tabindex="0"><table class="compact-table" aria-label="Chỉ tiêu A/B"><thead><tr>
    <th scope="col">Chỉ tiêu</th><th scope="col" class="num">A</th><th scope="col" class="num">B</th><th scope="col" class="num">Chênh lệch</th></tr></thead><tbody>
    ${metrics.map(([label, key, formatter]) => `<tr><th scope="row">${label}</th><td class="num">${formatter(a.totals[key])}</td><td class="num">${formatter(b.totals[key])}</td>
      <td class="num">${signed(Math.round(b.totals[key]) - Math.round(a.totals[key]), formatter)}</td></tr>`).join("")}</tbody></table></div>
    <details class="section-body section-details"><summary>So sánh số lượng theo SKU</summary>
      <div class="table-scroll section-scroll" role="region" aria-label="Chênh lệch theo mã hàng" tabindex="0"><table class="compact-table" aria-label="Số lượng A/B theo SKU"><thead><tr>
      <th scope="col">SKU</th><th scope="col" class="num">A</th><th scope="col" class="num">B</th><th scope="col" class="num">Chênh lệch</th></tr></thead><tbody>
      ${a.lines.map(row => {
        const qtyB = bRows.get(row.sku)?.buy_qty ?? 0;
        return `<tr><td>${esc(row.sku)}</td><td class="num">${fmt.format(row.buy_qty)}</td><td class="num">${fmt.format(qtyB)}</td><td class="num">${signed(qtyB - row.buy_qty, fmt.format)}</td></tr>`;
      }).join("")}</tbody></table></div>
    </details></section>`;
}

const sampleQuestions = [
  "Có bao nhiêu SKU cần đối chiếu đơn vị tính?",
  "Dự báo đang dùng dữ liệu đến ngày nào?",
  "Ngân sách 50 triệu thì đề xuất nhập bao nhiêu?",
  "Nếu giảm 10% thì nhập thế nào?",
];

function copilotPage() {
  return pageHead("Copilot", "Tra cứu kết quả, xem căn cứ hoặc thử một phương án trên bộ dữ liệu demo.") +
    `<section class="card"><div class="card-head"><div><h2>Hỏi về kế hoạch</h2><p>Chọn câu hỏi mẫu hoặc nhập câu hỏi về dữ liệu, dự báo và các phương án có sẵn.</p></div>${tag("Diễn giải cục bộ · demo", "blue")}</div>
    <div class="section-body">
      <div class="prompt-list">${sampleQuestions.map((question, index) =>
        `<button class="button" type="button" data-section="sample-question" data-value="${index}">${esc(question)}</button>`).join("")}</div>
      <form id="ask-copilot" class="ask-form"><label class="field"><span>Câu hỏi</span><input id="copilot-question" type="text" maxlength="280" required placeholder="Ví dụ: Ngân sách 75 triệu thì nhập bao nhiêu?"></label>
      <button class="button button-primary" type="submit">Gửi câu hỏi</button></form>
      <div id="copilot-history" aria-label="Trao đổi với Copilot">${copilotHistory()}</div>
    </div></section>`;
}

function replyTo(question) {
  const text = question.trim().toLocaleLowerCase("vi");
  if (!text) return;
  screens.draft = null;
  if (/đơn vị tính|đvt|ngoại lệ|đối chiếu/.test(text)) {
    screens.messages.push({ question, kind: "audit" });
  } else if (/ngày nào|đến ngày|kiểm định/.test(text) && /dự báo|bán hàng/.test(text)) {
    screens.messages.push({ question, kind: "forecast" });
  } else if (/giảm\s*10\s*%/.test(text) && !/giá bán|giá nhập|vốn|ngân sách|nhu cầu/.test(text)) {
    screens.draft = { question, selected: "demand10" };
  } else {
    const normalized = text.replace(/(\d)(?:[., ](?=\d{3}\b))/g, "$1");
    const matched = normalized.match(/(?:ngân sách|vốn)\s*(?:(?:là|còn)\s*)?(?:(45|50|75|90)\s*triệu|(45000000|50000000|75000000|90000000)\s*(?:đ|vnd))(?=\s|$|[.,!?])/);
    const cap = matched ? Number(matched[1] || Number(matched[2]) / 1e6) : 0;
    const scenario = {45: "cap45", 50: "cap50", 75: "base"}[cap];
    if (scenario && !/%|giá nhập|giá bán|giảm|tăng/.test(text)) screens.messages.push({ question, kind: "scenario", scenario });
    else if (/nhu cầu giảm\s*10\s*%|giảm nhu cầu\s*10\s*%/.test(text) && (!cap || cap === 75)) {
      screens.messages.push({ question, kind: "scenario", scenario: "demand10" });
    } else {
      screens.messages.push({ question, kind: "unsupported" });
    }
  }
  updateHistory();
}

function copilotHistory() {
  const turns = screens.messages.map(turn => {
    let answer;
    if (turn.kind === "audit") {
      answer = `<p>Có <strong>${Object.keys(data.conflicts).length} SKU cần đối chiếu đơn vị tính</strong>. Bộ demo có ${data.summary.exceptions_total} dòng ngoại lệ giao dịch.</p>
        <details class="answer-basis"><summary>Căn cứ trả lời</summary><p>Kiểm tra đơn vị tính từ lịch sử bán và báo cáo ngoại lệ giao dịch.</p></details>
        <a class="text-link" href="#du-lieu" data-link-audit="units">Mở danh sách đối chiếu ${icon("arrow")}</a>`;
    } else if (turn.kind === "forecast") {
      answer = `<p>Dữ liệu bán được dùng đến <strong>${toDate(data.forecast.cutoff)}</strong>. Kỳ dự báo là tháng ${esc(data.period.split("-").reverse().join("/"))}.</p>
        <details class="answer-basis"><summary>Căn cứ trả lời</summary><p>Kỳ kiểm định ${esc(data.forecast.evaluationMonths.join(", "))}.</p></details>
        <a class="text-link" href="#du-bao">Mở dự báo ${icon("arrow")}</a>`;
    } else if (turn.kind === "scenario") {
      const s = data.scenarios[turn.scenario];
      answer = `<p>Phương án <strong>${esc(s.name)}</strong> đề xuất nhập <strong>${fmt.format(s.totals.total_buy)} đơn vị</strong> với vốn <strong>${money(s.totals.purchase_cost)}</strong>.</p>
        <details class="answer-basis"><summary>Căn cứ trả lời</summary>
        ${facts([["Chi nhánh", data.branch], ["Ngày chốt tồn", toDate(data.stockDate)], ["Ngân sách", money(s.totals.budget)],
          ["Giả định", s.note], ["Lãi gộp mô phỏng", money(s.totals.gross_profit)]])}</details>
        <a class="text-link" href="#mo-phong" data-link-scenario="${turn.scenario}">So sánh với phương án cơ sở ${icon("arrow")}</a>`;
    } else {
      answer = '<p>Câu hỏi này nằm ngoài bộ tình huống demo. Bạn có thể hỏi về đơn vị tính, ngày chốt dự báo hoặc ngân sách 45, 50 hay 75 triệu.</p>';
    }
    return `<article class="conversation"><p class="question">${esc(turn.question)}</p><div class="answer"><strong>Copilot</strong>${answer}</div></article>`;
  }).join("");
  const draft = screens.draft ? `<form class="notice amber copilot-draft" id="confirm-copilot">
    <strong>Cần xác nhận tham số</strong><p>${esc(screens.draft.question)}</p>
    <p>Tỷ lệ 10% chưa được gắn với nhu cầu, giá nhập, giá bán hay ngân sách. Chọn phương án demo để xác nhận giả định.</p>
    <label class="field"><span>Phương án dùng để trả lời</span><select id="copilot-scenario">${scenarioOptions(screens.draft.selected)}</select></label>
    <div class="button-row"><button class="button button-primary" type="submit">Xác nhận phương án</button>${actionButton("cancel-draft", "Hủy bản nháp")}</div></form>` : "";
  return turns + draft || '<p class="muted compact-note">Chưa có câu hỏi trong phiên này.</p>';
}

function updateHistory() {
  const history = document.querySelector("#copilot-history");
  history.innerHTML = copilotHistory();
  paintIcons(history);
}

main.addEventListener("change", event => {
  switch (event.target.id) {
    case "demo-files": {
      const count = event.target.files.length;
      document.querySelector("#file-selection").textContent = count ? "Đã chọn " + count + " tệp" : "Chưa chọn tệp";
      screens.uploadSequence++;
      screens.upload = null;
      const status = document.querySelector("#import-status");
      status.textContent = "";
      status.className = "";
      break;
    }
    case "plan-scope":
      screens.onlyPlan = event.target.checked;
      renderForecastRows();
      break;
    case "scenario-a":
    case "scenario-b":
      screens[event.target.id.slice(-1)] = event.target.value;
      document.querySelector("#scenario-comparison").innerHTML = comparisonResult();
      break;
  }
});

main.addEventListener("input", event => {
  if (event.target.id === "forecast-search") {
    screens.forecastQuery = event.target.value;
    renderForecastRows();
  }
});

main.addEventListener("submit", event => {
  switch (event.target.id) {
    case "demo-import":
      event.preventDefault();
      verifyDemoFiles(document.querySelector("#demo-files"));
      break;
    case "ask-copilot": {
      event.preventDefault();
      const input = document.querySelector("#copilot-question");
      replyTo(input.value);
      input.value = "";
      if (screens.draft) document.querySelector("#copilot-scenario").focus();
      break;
    }
    case "confirm-copilot":
      event.preventDefault();
      screens.messages.push({ question: screens.draft.question, kind: "scenario", scenario: document.querySelector("#copilot-scenario").value });
      screens.draft = null;
      updateHistory();
      document.querySelector("#copilot-question").focus();
      break;
  }
});

document.addEventListener("click", event => {
  const route = event.target.closest("[data-link-audit], [data-link-scenario], [data-plan-sku]");
  if (route?.dataset.linkAudit) screens.audit = route.dataset.linkAudit;
  if (route?.dataset.linkScenario) {
    screens.a = "base";
    screens.b = route.dataset.linkScenario;
  }
  if (route?.dataset.planSku) {
    state.query = route.dataset.planSku;
    state.filter = "all";
  }
  const button = event.target.closest("[data-section]");
  if (!button) return;
  switch (button.dataset.section) {
    case "audit-tab":
      screens.audit = button.dataset.value;
      for (const option of main.querySelectorAll("[data-section=audit-tab]")) option.setAttribute("aria-pressed", option === button);
      document.querySelector("#audit-body").innerHTML = auditBody();
      paintIcons(main);
      break;
    case "risk":
      screens.risk = button.dataset.value;
      for (const option of main.querySelectorAll("[data-section=risk]")) option.setAttribute("aria-pressed", option === button);
      renderForecastRows();
      break;
    case "forecast-detail": showForecast(button.dataset.value); break;
    case "copy-scenario":
      screens.b = screens.a;
      document.querySelector("#scenario-b").value = screens.a;
      document.querySelector("#scenario-comparison").innerHTML = comparisonResult();
      break;
    case "sample-question":
      replyTo(sampleQuestions[Number(button.dataset.value)]);
      if (screens.draft) document.querySelector("#copilot-scenario").focus();
      break;
    case "cancel-draft":
      screens.draft = null;
      updateHistory();
      document.querySelector("#copilot-question").focus();
      break;
  }
});
