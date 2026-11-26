"use strict";

const data = window.retailPilotDemo;
const main = document.querySelector("#main");
const dialog = document.querySelector("#detail");
const detailBody = document.querySelector("#detail-body");
const state = { filter: "all", query: "", reviewed: false };
const narrow = window.matchMedia("(max-width: 600px)");
let detailTrigger;
const icons = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  package: '<path d="m3 7 9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10M7.5 5l9 4"/>',
  chevron: '<path d="m9 18 6-6-6-6"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  location: '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  warning: '<path d="M10.3 4.7 3 18a1.4 1.4 0 0 0 1.2 2h15.6a1.4 1.4 0 0 0 1.2-2L13.7 4.7a2 2 0 0 0-3.4 0ZM12 9v4m0 3h.01"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  clipboard: '<rect x="5" y="5" width="14" height="16" rx="2"/><rect x="9" y="3" width="6" height="4" rx="1" fill="currentColor"/><path d="M9 12h6m-6 4h6"/>',
  trend: '<path d="M3 4v16h18M6 15l5-5 4 3 5-7m-5 0h5v5"/>',
  compare: '<path d="M4 7h15m-4-4 4 4-4 4m5 6H5m4-4-4 4 4 4"/>',
  chat: '<path d="M20 16a2 2 0 0 1-2 2H9l-5 3v-5a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2zM7 9h9m-9 4h6"/>',
  upload: '<path d="M12 16V4m-5 5 5-5 5 5M4 16v4h16v-4"/>',
};

const icon = name => '<i data-icon="' + name + '" aria-hidden="true"></i>';
const fmt = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });
const toDate = value => value ? value.split("-").reverse().join("/") : "Chưa ghi nhận";
const money = value => fmt.format(value) + " đ";
const shortMoney = value => value >= 1e9 ? decimal.format(value / 1e9) + " tỷ đ" : decimal.format(value / 1e6) + " triệu đ";
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[ch]);
const tag = (label, color) => `<span class="tag ${color}"><span class="tag-dot"></span>${esc(label)}</span>`;
const planStatus = () => state.reviewed ? tag("Đã kiểm tra · demo", "green") : tag("Bản đề xuất", "blue");

function paintIcons(root = document) {
  for (const node of root.querySelectorAll("[data-icon]:empty")) {
    node.setAttribute("aria-hidden", "true");
    node.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${icons[node.dataset.icon]}</svg>`;
  }
}

function context() {
  const period = data.period.split("-").reverse().join("/");
  const values = [
    ["location", "Chi nhánh", data.branch],
    ["calendar", "Kỳ dự báo", "Tháng " + period],
    ["database", "Ngày chốt tồn", toDate(data.stockDate)],
  ];
  return `<section class="context" aria-label="Ngữ cảnh dữ liệu">${values.map(([symbol, label, value]) =>
    `<div class="context-item"><span class="context-icon">${icon(symbol)}</span><div><small>${label}</small><strong>${esc(value)}</strong></div></div>`
  ).join("")}</section>`;
}

function chart() {
  const values = data.months;
  const ceiling = Math.ceil(Math.max(...values.map(x => x.revenue)) / 500e6) * 500e6;
  const width = narrow.matches ? 350 : 1030;
  const left = narrow.matches ? 45 : 58;
  const right = width - (narrow.matches ? 20 : 52);
  const x = i => left + (i * (right - left) / (values.length - 1));
  const y = m => 165 - m.revenue * 140 / ceiling;
  const points = values.map((m, i) => `${x(i)},${y(m)}`).join(" ");
  return `<figure class="chart" aria-label="Doanh thu theo tháng">
    <svg viewBox="0 0 ${width} 195" role="img" aria-label="Biểu đồ doanh thu theo tháng. Bảng số liệu có thể mở ở nút Xem số liệu.">
      <defs><linearGradient id="area" x2="0" y2="1"><stop offset="0" stop-color="#dce9ff" stop-opacity=".95"/><stop offset="1" stop-color="#edf3ff" stop-opacity=".4"/></linearGradient></defs>
      ${[0, .5, 1].map((piece, i) => `<path d="M${left} ${165-i*70}H${right}" stroke="#dde6f2"/>
        <text x="2" y="${169-i*70}">${piece ? decimal.format(ceiling*piece/1e9)+" tỷ" : "0"}</text>`).join("")}
      <polygon points="${left},165 ${points} ${right},165" fill="url(#area)"/>
      <polyline points="${points}" fill="none" stroke="#2b5fbf" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
      ${values.map((m, i) => `<circle cx="${x(i)}" cy="${y(m)}" r="4" fill="${m.is_complete_period ? "#2b5fbf" : "#ab600b"}" stroke="white" stroke-width="2"/>
        ${narrow.matches && i % 2 !== 0 && i !== values.length - 1 ? "" : `<text x="${x(i)}" y="189" text-anchor="middle">T${Number(m.year_month.slice(5))}</text>`}`).join("")}
    </svg>
    <figcaption><span class="tag amber"><span class="tag-dot"></span>Kỳ chưa đủ</span> Dữ liệu bán hàng đến ${toDate(data.summary.date_max)}</figcaption>
  </figure>`;
}

function overview() {
  const s = data.summary;
  const t = data.totals;
  const share = t.purchase_cost / t.budget * 100;
  const metrics = [
    ["Doanh thu ghi nhận", shortMoney(s.total_revenue), "Từ đầu bộ dữ liệu"],
    ["Lãi gộp ghi nhận", shortMoney(s.total_gross_profit), "Trên các dòng đủ giá vốn"],
    ["SKU có giao dịch", fmt.format(s.unique_skus_active), fmt.format(s.valid_rows) + " dòng bán hợp lệ"],
    ["Ngoại lệ giao dịch", fmt.format(s.exceptions_total), "Theo kết quả kiểm tra hóa đơn"],
  ];
  return `<div class="page-head"><div><h1>Tổng quan</h1><p>Theo dõi tình trạng dữ liệu và phương án nhập hàng của chi nhánh.</p></div><a class="button button-primary" href="#ke-hoach">Mở kế hoạch ${icon("arrow")}</a></div>
    ${context()}
    <div class="overview-grid">
      <section class="card"><div class="card-head"><div><h2>Việc cần xử lý</h2><p>Kiểm tra trước khi chốt số lượng nhập</p></div></div>
        <ul class="worklist">
          <li><button class="task" type="button" data-action="conflicts"><span class="task-icon amber">${icon("warning")}</span><span class="task-text"><strong>${Object.keys(data.conflicts).length} SKU cần đối chiếu đơn vị tính</strong><small>Xem mã hàng và đơn vị xuất hiện trong lịch sử bán.</small></span>${icon("chevron")}</button></li>
          <li><a class="task" href="#ke-hoach"><span class="task-icon blue">${icon("clipboard")}</span><span class="task-text"><strong>Kiểm tra phương án nhập kỳ này</strong><small>${fmt.format(data.lines.length)} SKU trong phạm vi · ${money(t.purchase_cost)} vốn đề xuất</small></span>${icon("chevron")}</a></li>
        </ul>
      </section>
      <section class="card plan-preview"><div class="card-head"><div><h2>Kế hoạch đang làm</h2><p>${esc(data.scope)} · Bổ sung giữa kỳ</p></div>${planStatus()}</div>
        <div class="plan-values"><div><span>Vốn đề xuất</span><strong>${money(t.purchase_cost)}</strong></div><div><span>Số lượng đề xuất</span><strong>${fmt.format(t.total_buy)} <small>đơn vị</small></strong></div></div>
        <div class="progress-area"><div class="progress-row"><span>${decimal.format(share)}% ngân sách</span><span>Hạn mức ${shortMoney(t.budget)}</span></div><progress value="${share}" max="100" aria-label="Tỷ lệ dùng ngân sách"></progress></div>
        <a class="text-link" href="#ke-hoach">Xem phương án ${icon("arrow")}</a>
      </section>
    </div>
    <h2>Kết quả kinh doanh</h2>
    <div class="metric-grid">${metrics.map(([name, value, note]) => `<article class="card metric"><small>${name}</small><strong>${value}</strong><p>${note}</p></article>`).join("")}</div>
    <section class="card"><div class="card-head"><div><h2>Doanh thu theo tháng</h2><p>Giá trị bán ghi nhận từ hóa đơn đã đối chiếu</p></div><button class="button" type="button" data-action="months">Xem số liệu</button></div>${chart()}</section>`;
}

function plan() {
  const t = data.totals;
  const cells = [
    ["Ngân sách", money(t.budget)], ["Vốn đề xuất", money(t.purchase_cost)],
    ["Ngân sách còn lại", money(t.budget_remaining)], ["Lãi gộp mô phỏng", money(t.gross_profit)],
  ];
  return `<div class="page-head"><div><h1>Kế hoạch nhập hàng</h1><p>${esc(data.scope)} · Bổ sung giữa kỳ · Nguồn dự báo AI và cơ sở</p></div>
    <button type="button" class="button button-primary" data-action="review">Kiểm tra phương án ${icon("arrow")}</button></div>
    ${context()}
    <section class="card budget-strip" aria-label="Ngân sách và kết quả mô phỏng">${cells.map(([label, value], i) =>
      `<div class="budget-item ${i === 1 ? "highlight" : ""}"><span>${label}</span><strong>${value}</strong></div>`).join("")}</section>
    <section class="card table-card">
      <div class="card-head"><div><h2>Đề xuất theo SKU</h2><p>Chọn mã hàng để xem căn cứ tính và điều kiện mua.</p></div>${planStatus()}</div>
      <div class="table-tools"><div class="filters" role="group" aria-label="Lọc đề xuất">
        ${[["all", "Tất cả"], ["buy", "Có đề xuất"], ["unmet", "Còn thiếu"]].map(([id, label]) =>
          `<button type="button" class="filter-button" data-filter="${id}" aria-pressed="${state.filter === id}">${label}</button>`).join("")}
        </div><label class="search">${icon("search")}<span class="sr-only">Tìm SKU hoặc tên hàng</span><input id="plan-search" type="search" placeholder="Tìm SKU hoặc tên hàng" value="${esc(state.query)}"></label>
      </div>
      <div class="table-scroll" role="region" aria-label="Bảng đề xuất có thể cuộn" tabindex="0"><table aria-label="Đề xuất theo SKU"><thead><tr>
        <th scope="col">Sản phẩm / SKU</th><th scope="col" class="num">Nhu cầu còn lại</th><th scope="col" class="num">Tồn có thể bán</th><th scope="col" class="num">Hàng về kịp kỳ</th><th scope="col" class="num">Đề xuất nhập</th><th scope="col" class="num">Vốn nhập</th>
      </tr></thead><tbody id="plan-rows"></tbody></table></div>
      <ul class="mobile-lines" id="mobile-rows" aria-label="Danh sách SKU"></ul>
      <div class="table-foot"><span id="row-count" aria-live="polite"></span><span>${fmt.format(t.total_buy)} đơn vị trong toàn phương án</span></div>
    </section>`;
}

function renderRows() {
  const q = state.query.trim().toLocaleLowerCase("vi");
  const rows = data.lines.filter(row => (state.filter !== "buy" || row.buy_qty > 0)
    && (state.filter !== "unmet" || row.unmet_qty > 0)
    && `${row.sku} ${row.product_name}`.toLocaleLowerCase("vi").includes(q));
  const sku = row => `<button class="sku-button" type="button" data-action="sku" data-sku="${esc(row.sku)}">${esc(row.product_name)}<small>${esc(row.sku)} · ${esc(row.unit)}</small></button>`;
  document.querySelector("#plan-rows").innerHTML = rows.map(row =>
    `<tr><td class="name-cell">${sku(row)}</td><td class="num">${fmt.format(row.demand)}</td><td class="num">${fmt.format(row.opening_stock)}</td><td class="num">${fmt.format(row.incoming_stock)}</td><td class="num amount">${fmt.format(row.buy_qty)}</td><td class="num">${money(row.purchase_cost)}</td></tr>`
  ).join("") || '<tr><td class="empty" colspan="6">Không có mã phù hợp. Thử đổi từ khóa hoặc chọn Tất cả.</td></tr>';
  document.querySelector("#mobile-rows").innerHTML = rows.map(row =>
    `<li>${sku(row)}<div class="mobile-metrics"><span><small>Đề xuất nhập</small><strong>${fmt.format(row.buy_qty)}</strong></span><span><small>Vốn nhập</small><strong>${money(row.purchase_cost)}</strong></span></div></li>`
  ).join("") || '<li class="empty">Không có mã phù hợp.</li>';
  document.querySelector("#row-count").textContent = `${rows.length} / ${data.lines.length} SKU`;
}

function render(focus = false) {
  const pages = {
    "tong-quan": ["Tổng quan", overview],
    "du-lieu": ["Dữ liệu", dataPage],
    "du-bao": ["Dự báo", forecastPage],
    "ke-hoach": ["Kế hoạch nhập hàng", plan],
    "mo-phong": ["Mô phỏng A/B", comparePage],
    copilot: ["Copilot", copilotPage],
  };
  const hash = window.location.hash.slice(1);
  const page = Object.hasOwn(pages, hash) ? hash : "tong-quan";
  document.querySelector("#crumb").textContent = pages[page][0];
  document.title = pages[page][0] + " · RetailPilot AI";
  for (const link of document.querySelectorAll("[data-page]")) {
    if (link.dataset.page === page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  main.innerHTML = pages[page][1]();
  if (page === "ke-hoach") renderRows();
  if (page === "du-bao") renderForecastRows();
  paintIcons(main);
  if (focus) {
    window.scrollTo(0, 0);
    main.focus({ preventScroll: true });
  }
}

function facts(entries) {
  return `<dl class="facts">${entries.map(([name, value]) => `<div><dt>${esc(name)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>`;
}

function openDetail(kicker, title, html) {
  detailTrigger = document.activeElement;
  document.querySelector("#detail-kicker").textContent = kicker;
  document.querySelector("#detail-title").textContent = title;
  detailBody.innerHTML = html;
  paintIcons(detailBody);
  dialog.showModal();
  dialog.scrollTop = 0;
}

function showSku(row) {
  const detail = [
    ["Nhu cầu còn lại trong kỳ", fmt.format(row.demand)], ["Tồn có thể bán", fmt.format(row.opening_stock)],
    ["Hàng về kịp kỳ", fmt.format(row.incoming_stock)], ["Đề xuất nhập", fmt.format(row.buy_qty)],
    ["Số lượng còn thiếu", fmt.format(row.unmet_qty)], ["Giá nhập", money(row.adj_cost)],
    ["Quy cách kiện", fmt.format(row.pack_size)], ["Số lượng đặt tối thiểu", fmt.format(row.minimum_order_qty)],
    ["Ngày dự kiến nhận đơn mới", toDate(row.order_arrival)], ["Vốn nhập", money(row.purchase_cost)],
  ];
  openDetail(row.sku + " · " + row.unit, row.product_name,
    "<p>Nhu cầu, tồn và điều kiện mua dùng để lập phương án bổ sung giữa kỳ.</p>" + facts(detail));
}

function showConflicts() {
  const entries = Object.entries(data.conflicts);
  openDetail("Chất lượng dữ liệu", entries.length + " SKU cần đối chiếu ĐVT",
    "<p>Đối chiếu các đơn vị ghi nhận trong hóa đơn trước khi dùng những mã này cho dự báo.</p>" +
    `<label class="search">${icon("search")}<span class="sr-only">Tìm mã cần đối chiếu</span><input id="conflict-search" type="search" placeholder="Tìm mã cần đối chiếu"></label>
      <ul class="conflicts" id="conflict-list"></ul><p id="conflict-count" role="status"></p><a class="text-link" href="#du-lieu" data-link-audit="units" data-close-detail>Mở màn Dữ liệu ${icon("arrow")}</a>`);
  function list(query) {
    const matches = entries.filter(([sku]) => sku.toLowerCase().includes(query.toLowerCase().trim()));
    document.querySelector("#conflict-list").innerHTML = matches.map(([sku, units]) =>
      `<li><strong>${esc(sku)}</strong><span>${esc(units.map(u => u === "—" ? "Chưa rõ" : u).join(" / "))}</span></li>`
    ).join("");
    document.querySelector("#conflict-count").textContent = matches.length ? matches.length + " mã phù hợp" : "Không tìm thấy mã phù hợp.";
  }
  list("");
  document.querySelector("#conflict-search").addEventListener("input", event => list(event.target.value));
}

function showReview() {
  const t = data.totals;
  openDetail("Bản mẫu thao tác", "Kiểm tra phương án",
    facts([["Chi nhánh", data.branch], ["Ngày chốt tồn", toDate(data.stockDate)],
      ["Ngân sách", money(t.budget)], ["Vốn đề xuất", money(t.purchase_cost)], ["Số lượng đề xuất", fmt.format(t.total_buy)]])
      + '<div class="notice blue">Xác nhận ở đây chỉ cập nhật trạng thái của bản mẫu.</div>'
      + '<label class="review-check"><input id="review-check" type="checkbox">Tôi đã xem số lượng, vốn và ngày nhận hàng.</label>'
      + '<button class="button button-primary" type="button" data-action="mark-reviewed" disabled>Đánh dấu đã kiểm tra</button>');
  document.querySelector("#review-check").addEventListener("change", event => {
    detailBody.querySelector("[data-action=mark-reviewed]").disabled = !event.target.checked;
  });
}

document.addEventListener("click", event => {
  if (event.target.closest("[data-close-detail]") && dialog.open) dialog.close();
  const button = event.target.closest("button");
  if (!button) return;
  if (button.id === "sources") {
    openDetail("Bộ dữ liệu demo", "Nguồn dữ liệu", "<p>Số liệu được tính từ ba tệp KiotViet mẫu của RetailPilot.</p>" +
      `<ul class="file-list">${data.files.map((file, i) => `<li><small>${["Lịch sử bán", "Tồn kho", "Điều kiện mua"][i]}</small>${esc(file)}</li>`).join("")}</ul>`);
  }
  if (button.dataset.filter) {
    state.filter = button.dataset.filter;
    for (const option of main.querySelectorAll("[data-filter]")) option.setAttribute("aria-pressed", option === button);
    renderRows();
  }
  switch (button.dataset.action) {
    case "conflicts": showConflicts(); break;
    case "months":
      openDetail("Kết quả kinh doanh", "Doanh thu theo tháng",
        facts(data.months.map(row => [row.year_month + (row.is_complete_period ? "" : " · Kỳ chưa đủ"), money(row.revenue)])));
      break;
    case "sku": showSku(data.lines.find(row => row.sku === button.dataset.sku)); break;
    case "review": showReview(); break;
    case "mark-reviewed":
      state.reviewed = true;
      dialog.close();
      render();
      main.querySelector("[data-action=review]").focus();
      break;
  }
});

main.addEventListener("input", event => {
  if (event.target.id === "plan-search") {
    state.query = event.target.value;
    renderRows();
  }
});
window.addEventListener("hashchange", () => {
  if (window.location.hash !== "#main") render(true);
});
dialog.addEventListener("close", () => {
  if (detailTrigger?.isConnected) detailTrigger.focus();
  detailTrigger = null;
});
dialog.addEventListener("keydown", event => {
  if (event.key === "Escape" && event.target.type === "search") {
    event.preventDefault();
    dialog.close();
  }
});
narrow.addEventListener("change", () => {
  const figure = main.querySelector(".chart");
  if (figure) figure.outerHTML = chart();
});
document.addEventListener("DOMContentLoaded", () => {
  paintIcons();
  if (data?.scenarios) render();
  else main.textContent = "Chưa tải được dữ liệu của bản mẫu.";
});
