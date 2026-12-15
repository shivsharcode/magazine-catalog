import { createBook } from "./book.js";
const $ = (s) => document.querySelector(s),
  main = $("main"),
  modal = $("dialog");
// Begin fetching the right banner while the home catalog loads.
if (["", "#home", "#publications"].includes(location.hash)) {
  const preload = document.createElement("link");
  preload.rel = "preload";
  preload.as = "image";
  preload.href = matchMedia("(max-width: 760px)").matches
    ? "/static/amritsar-900.webp"
    : "/static/amritsar-1560.webp";
  document.head.append(preload);
}
const [icons, catalog] = await Promise.all([
  fetch("/static/icons.json").then((r) => r.json()),
  fetch("/api").then((r) => r.json()),
]);
const I = (k) => icons[k];
const art =
  "graduation-cap drama utensils handshake megaphone shopping-bag briefcase-business users trophy monitor chart-column trending-up contact shield target settings camera notebook-pen network heart-handshake lightbulb mic leaf telescope smile code".split(
    " ",
  );
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const { bodies, issues, user, accounts, featured_id, pinned } = catalog;
const featured = issues.find((issue) => issue.id === featured_id) ?? issues[0];
let saved = JSON.parse(localStorage.folio || "[]"),
  filter = 0,
  turn,
  back = "#home";
const count = (n) => n + " publication" + (n === 1 ? "" : "s");
const save = (id) =>
  `<button class="save ${saved.includes(id) ? "marked" : ""}" data-save="${id}" aria-label="${saved.includes(id) ? "Remove from saved" : "Save publication"}" title="Save publication">${I("bookmark")}</button>`;
const search = (placeholder) =>
  `<label class="search">${I("search")}<input type="search" placeholder="${placeholder}" aria-label="${placeholder}"></label>`;
function directory() {
  let q = $(".search input").value.toLowerCase();
  $(".cards").innerHTML =
    bodies
      .map((name, j) => {
        if (
          (filter && filter !== (j < 10 ? 1 : j < 22 ? 2 : 3)) ||
          !name.toLowerCase().includes(q)
        )
          return "";
        return `<a class="card" href="#body/${j}"><span class="tile t${j % 6}">${I(art[j])}</span><div><strong>${name}</strong><small>${count(issues.filter((x) => x.body === j).length)}</small></div>${I("arrow-up-right")}</a>`;
      })
      .join("") || "<p>No matching student bodies.</p>";
}
function featureBanner(issue) {
  if (!issue) return "";
  const { id, title, body, pages } = issue;
  return `<section class="hero">
    <div class="label">Featured publication</div>
    <h1 class="${title.length > 12 ? "long-title" : ""}" title="${esc(title)}">${esc(title)}</h1>
    <a class="by" href="#body/${body}">${bodies[body]}</a>
    <p>${id === 1 ? "June 2023 <b>·</b> Volume 5, Edition 2 <b>·</b> " : ""}${pages} ${pages === 1 ? "page" : "pages"}</p>
    <div class="row"><a class="btn" href="#read/${id}">${I("book-open")} Read issue</a>${save(id)}</div>
    <a class="book" href="#read/${id}"><img alt="${esc(title)} cover" src="/issue/${id}/cover?size=thumb"></a>
  </section>`;
}
function studentBodies() {
  main.innerHTML = `<div class="heading"><h2>Student bodies</h2>${search("Search student bodies")}</div>
<div class="tabs">${["All", "Committees", "Clubs", "Cells"].map((s, i) => `<button data-tab="${i}" class="${filter === i ? "active" : ""}">${s} <span>${[26, 10, 12, 4][i]}</span></button>`).join("")}</div><div class="cards"></div>`;
  $(".search input").oninput = directory;
  directory();
}
function listing(title, list, intro = "") {
  main.innerHTML = `${intro}<div class="heading"><h2>${title}</h2>${search("Search publications")}</div><div class="issues"></div>`;
  function draw() {
    const q = $(".search input").value.toLowerCase();
    $(".issues").innerHTML =
      list
        .filter((x) =>
          (x.title + bodies[x.body] + (x.id === 1 ? "June 2023" : ""))
            .toLowerCase()
            .includes(q),
        )
        .map(
          (x) =>
            `<article><a href="#read/${x.id}"><img loading="lazy" decoding="async" src="/issue/${x.id}/cover?size=thumb" alt="Read ${esc(x.title)}"><h3>${esc(x.title)}${x.id === 1 ? " · June 2023" : ""}</h3></a><small>${bodies[x.body]} · ${x.pages} pages</small><div class="row"><a class="btn" href="#read/${x.id}">Read issue</a>${save(x.id)}${download(x)}</div></article>`,
        )
        .join("") ||
      `<p>${q ? "No matching publications." : title === "Saved" ? "Use the bookmark icon to save issues on this device." : "No publications yet."}</p>`;
  }
  $(".search input").oninput = draw;
  draw();
}
const download = (x) =>
  x.download
    ? `<a aria-label="Download PDF" title="Download PDF" href="/issue/${x.id}/download">${I("download")}</a>`
    : "";
function reader(x) {
  let page = 1,
    double = innerWidth > 760,
    zoom = 1,
    grid = false;
  main.innerHTML = `<section id="reader"><div class="bar"><a href="${back}" aria-label="Close reader">${I("x")}</a><strong>${esc(x.title)}</strong>${download(x)}${save(x.id)}</div><div id="stage"></div><div class="bar controls">${["chevron-left", "chevron-right", "file-text", "grid-2x2", "zoom-out", "zoom-in", "maximize"].map((k, i) => `<button aria-label="${["Previous", "Next", "Toggle spread", "Thumbnails", "Zoom out", "Zoom in", "Fullscreen"][i]}">${I(k)}</button>`).join("")}<input aria-label="Page" type="range" min="1" max="${x.pages}"><output></output></div></section>`;
  const stage = $("#stage"),
    range = $(".controls input"),
    buttons = [...document.querySelectorAll(".controls button")];
  const book = createBook(stage, x);
  function draw(direction = 0) {
    if (double && page > 1) page -= page % 2;
    const end = double && page > 1 ? Math.min(page + 1, x.pages) : page;
    range.value = page;
    $("output").textContent =
      (end === page ? page : page + "–" + end) + " / " + x.pages;
    buttons[0].disabled = page === 1;
    buttons[1].disabled = end === x.pages;
    buttons[2].classList.toggle("on", double);
    buttons[3].classList.toggle("on", grid);
    if (grid) book.thumbnails();
    else book.show(page, end, double, zoom, direction);
  }
  turn = (d) => {
    page = Math.min(
      x.pages,
      Math.max(1, page + (double && page !== 1 ? 2 : 1) * d),
    );
    grid = false;
    draw(d);
  };
  stage.onclick = (e) => {
    let t = e.target.closest("[data-page]");
    if (t) {
      page = +t.dataset.page;
      grid = false;
      draw();
    }
  };
  range.oninput = () => {
    page = +range.value;
    grid = false;
    draw();
  };
  buttons.forEach(
    (b, i) =>
      (b.onclick = () => {
        if (i < 2) return turn(i ? 1 : -1);
        if (i === 6)
          return document.fullscreenElement
            ? document.exitFullscreen()
            : $("#reader").requestFullscreen();
        if (i === 2) double = !double;
        if (i === 3) grid = !grid;
        else grid = false;
        if (i === 4 || i === 5)
          zoom = Math.max(1, Math.min(4, zoom + (i === 4 ? -0.25 : 0.25)));
        draw();
      }),
  );
  draw();
}
document.onkeydown = (e) => {
  if (
    turn &&
    e.target.type !== "range" &&
    ["ArrowLeft", "ArrowRight"].includes(e.key)
  )
    turn(e.key === "ArrowLeft" ? -1 : 1);
};
const email = '<label>Email<input name="email" type="email" required></label>';
const password = (label, min = 10, name = "password") =>
  `<label>${label}<input type="password" name="${name}" minlength="${min}" required></label>`;
function form(action, title, fields, submit) {
  modal.innerHTML = `<button aria-label="Close" class="close">${I("x")}</button><h2>${title}</h2><form action="${action}">${fields}<output></output><button class="btn">${submit}</button></form>`;
  $(".close").onclick = () => modal.close();
  modal.showModal();
}
function uploadForm() {
  form(
    "upload",
    "Upload publication",
    `
    <label>Publication name<input name="title" maxlength="140" required></label>
    <label>Magazine or paper (PDF)<input name="pdf" type="file" accept="application/pdf,.pdf" required></label>
    <label>Cover (JPG or PNG) <span>Optional</span><input name="cover" type="file" accept="image/jpeg,image/png,.jpg,.jpeg,.png"></label>
    <small class="cover-note">Leave blank to use the standard Folio cover.</small>
    <button class="remove-cover" type="button" hidden>Remove cover</button>
    <label><input type="checkbox" name="download"> Allow PDF downloads</label>
    <div class="upload-size"><progress max="1" value="0" aria-label="Upload size"></progress><small aria-live="polite"></small></div>
  `,
    "Publish",
  );
  const f = modal.querySelector("form");
  const progress = f.querySelector("progress"),
    status = f.querySelector(".upload-size small");
  const button = f.querySelector(".btn");
  const remove = f.querySelector(".remove-cover");
  const cover = f.elements.namedItem("cover");
  remove.onclick = () => {
    cover.value = "";
    update();
    cover.focus();
  };
  const limit = 52 * 1024 ** 2;
  function update() {
    remove.hidden = !cover.files.length;
    f.querySelector(".cover-note").hidden = !remove.hidden;
    const bytes = [...f.querySelectorAll("input[type=file]")].reduce(
      (sum, i) => sum + (i.files[0]?.size || 0),
      0,
    );
    progress.value = bytes / limit;
    progress.setAttribute("aria-label", "Upload size");
    status.textContent = bytes
      ? (bytes / 1024 ** 2).toFixed(2) + " of 52 MiB selected"
      : "Up to 52 MiB for both files together";
    button.disabled = bytes > limit;
    f.querySelector("output").textContent = button.disabled
      ? "Selected files exceed 52 MiB. Use smaller files or remove the cover."
      : "";
  }
  f.onchange = update;
  update();
  f.onsubmit = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (button.disabled) return;
    const data = new FormData(f);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/manage/upload");
    xhr.setRequestHeader("X-Catalog", "1");
    xhr.responseType = "json";
    xhr.timeout = 10 * 60 * 1000;
    const fields = [...modal.querySelectorAll("input,button")];
    fields.forEach((field) => (field.disabled = true));
    modal.oncancel = (e) => e.preventDefault();
    button.textContent = "Publishing…";
    f.querySelector("output").textContent = "";
    progress.setAttribute("aria-label", "Upload progress");
    progress.value = 0;
    status.textContent = "Starting upload…";
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        progress.value = event.loaded / event.total;
        status.textContent =
          event.loaded === event.total
            ? "Checking files and saving…"
            : "Uploading " + Math.floor(progress.value * 100) + "%";
      }
    };
    xhr.onloadend = () => {
      modal.oncancel = null;
      if (xhr.status === 200 && xhr.response?.ok) {
        location.reload();
        return;
      }
      fields.forEach((field) => (field.disabled = false));
      button.textContent = "Publish";
      update();
      const fallback =
        xhr.status === 413
          ? "The server rejected the upload size. Try a smaller PDF or omit the cover."
          : xhr.status
            ? "Publication failed (HTTP " + xhr.status + "). Please try again."
            : "Connection interrupted. Check your dashboard before trying again.";
      f.querySelector("output").textContent = xhr.response?.error || fallback;
    };
    xhr.send(data);
  };
}

function featureSettings() {
  return `<section class="feature-settings">
    <h3>Featured publication</h3>
    <p>${pinned ? "Pinned" : "Latest upload"} on the homepage · <a href="#read/${featured.id}">${esc(featured.title)}</a> · ${bodies[featured.body]}</p>
    <form action="feature">
      <select aria-label="Featured publication" name="issue">
        <option value="latest">Automatic — latest upload</option>
        ${issues.map((x) => `<option value="${x.id}" ${pinned && x.id === featured.id ? "selected" : ""}>${esc(x.title)}${x.id === 1 ? " · June 2023" : ""} · ${bodies[x.body]} (#${x.id})</option>`).join("")}
      </select>
      <button class="btn">Save selection</button>
      <output></output>
    </form>
    <small>Choose a publication to keep it on the homepage until you change it.</small>
  </section>`;
}
function publicationManager() {
  return `<section class="publication-manager">
    <div class="heading"><h3>Publications (${issues.length})</h3>
      ${issues.length ? search("Find a title or student body") : ""}
    </div>
    <div class="publication-list"></div>
  </section>`;
}

function showPublications() {
  const query =
    $(".publication-manager input")?.value.trim().toLowerCase() || "";
  $(".publication-list").innerHTML =
    issues
      .filter((x) =>
        [x.title, bodies[x.body], x.id === 1 ? "June 2023" : ""]
          .join(" ")
          .toLowerCase()
          .includes(query),
      )
      .map(
        (x) => `<div class="entry">
    <img loading="lazy" src="/issue/${x.id}/cover?size=thumb" alt="">
    <div><a href="#read/${x.id}">${esc(x.title)}${x.id === 1 ? " · June 2023" : ""}</a>
      <small>${bodies[x.body]} · #${x.id}${x.id === featured?.id ? " · Featured" : ""}</small>
    </div>
    <button data-action="delete-publication" data-id="${x.id}" aria-label="Delete ${esc(x.title)}">Delete</button>
  </div>`,
      )
      .join("") ||
    `<p>${issues.length ? "No matching publications." : "No publications yet."}</p>`;
}

function confirmDeletion(issue) {
  const change =
    issue.id !== featured?.id
      ? ""
      : issues.length === 1
        ? "The homepage will have no featured publication."
        : "The homepage will feature the latest remaining upload.";
  form(
    "delete-publication",
    "Delete publication?",
    `<input type="hidden" name="id" value="${issue.id}">
    <p class="delete-title"><strong>${esc(issue.title)}${issue.id === 1 ? " · June 2023" : ""}</strong>
    <small>${bodies[issue.body]} · #${issue.id}</small></p>
    <p>This permanently removes the publication from Folio for everyone. ${change}</p>
    <p>This action cannot be undone.</p>`,
    "Delete publication",
  );
  const cancel = document.createElement("button");
  cancel.className = "cancel-delete";
  cancel.textContent = "Cancel";
  cancel.onclick = () => modal.close();
  modal.append(cancel);
  cancel.focus();
}

function dashboard() {
  let admin = user.body === null;
  main.innerHTML =
    `<div class="heading"><h2>${admin ? "Admin dashboard" : bodies[user.body]}</h2><button data-action="logout">Sign out</button></div><p>${esc(user.email)} · <button data-action="password">Profile & password</button></p>${admin && featured ? featureSettings() : ""}${admin ? publicationManager() : ""}<div class="heading"><h3>${admin ? "Student body accounts" : "Publications"}</h3><button class="btn" data-action="${admin ? "create" : "upload"}">${I("plus")}${admin ? "Create account" : "Upload publication"}</button></div>` +
    (admin ? accounts : issues.filter((x) => x.body === user.body))
      .map(
        (x, i) =>
          `<div class="entry">${admin ? esc(x.email) + " · " + bodies[x.body] : esc(x.title)}<button data-action="${admin ? "remove" : "toggle"}" data-id="${admin ? i : x.id}">${admin ? "Revoke access" : x.download ? "Disable download" : "Allow download"}</button></div>`,
      )
      .join("");
  if (admin) {
    const input = $(".publication-manager input");
    if (input) input.oninput = showPublications;
    showPublications();
  }
}
async function post(action, data) {
  const res = await fetch(
    "/" + (action === "login" ? "" : "manage/") + action,
    { method: "POST", body: data, headers: { "X-Catalog": "1" } },
  );
  if (!res.ok)
    throw Error((await res.json().catch(() => ({}))).error || "Request failed");
  if (action === "login" || action === "logout")
    history.replaceState(null, "", action === "login" ? "#dashboard" : "#home");
  if (action === "password") alert("Password updated.");
  location.reload();
}
document.onsubmit = async (e) => {
  e.preventDefault();
  let f = e.target;
  f.querySelector("button").disabled = true;
  try {
    await post(f.getAttribute("action"), new FormData(f));
  } catch (err) {
    f.querySelector("output").textContent = err.message;
    f.querySelector("button").disabled = false;
  }
};
document.onclick = (e) => {
  let b = e.target.closest("button");
  if (!b) return;
  let { tab, save: id, action: a, id: key } = b.dataset;
  if (tab) {
    filter = +tab;
    $(".tabs .active").classList.remove("active");
    b.classList.add("active");
    directory();
  }
  if (id) {
    saved = saved.includes(+id)
      ? saved.filter((v) => v !== +id)
      : [...saved, +id];
    localStorage.folio = JSON.stringify(saved);
    if (location.hash === "#saved") route();
    else b.outerHTML = save(+id);
  }
  if (a === "login")
    form(
      a,
      "Publisher login",
      "<p>For student bodies and administrators. Reading is open to everyone.</p>" +
        email +
        password("Password", 1),
      "Log in",
    );
  if (a === "create")
    form(
      a,
      "Create account",
      '<label>Student body<select name="body">' +
        bodies.map((s, i) => `<option value="${i}">${s}</option>`).join("") +
        "</select></label>" +
        email +
        password("Initial password (10+ characters)"),
      "Create account",
    );
  if (a === "password")
    form(
      a,
      "Profile",
      "<p>" +
        esc(user.email) +
        "</p>" +
        password("Current password", 1, "current") +
        password("New password (10+ characters)"),
      "Change password",
    );
  if (a === "delete-publication" && user?.body === null) {
    const issue = issues.find((x) => x.id === Number(key));
    if (issue) confirmDeletion(issue);
  }
  if (a === "upload") uploadForm();
  if (["logout", "toggle", "remove"].includes(a)) {
    let data = new FormData();
    if (a === "remove") {
      if (!confirm("Revoke this account? Publications will remain available."))
        return;
      data.set("email", accounts[key].email);
    } else data.set("id", key);
    post(a, data).catch((err) => alert(err.message));
  }
};
function route() {
  turn = null;
  modal.close();
  const [path, id] = location.hash.slice(1).split("/"),
    x = issues.find((v) => v.id === +id);
  document.body.classList.toggle("reading", path === "read" && !!x);
  if (path === "read" && x) return reader(x);
  back = location.hash || "#home";
  const section =
    path === "body"
      ? "student-bodies"
      : path === "publications" || !path
        ? "home"
        : path;
  $("header").innerHTML =
    `<div class="wrap"><a href="#home" class="logo">${I("book-open")}Folio<span>IIM Amritsar</span></a><nav>${[
      ["home", "Home"],
      ["student-bodies", "Student bodies"],
      ["saved", I("bookmark") + "Saved"],
    ]
      .map(
        ([k, s]) =>
          `<a href="#${k}" class="${section === k ? "selected" : ""}">${s}</a>`,
      )
      .join(
        "",
      )}</nav>${user ? `<a class="login" href="#dashboard">${I("user-round")} Dashboard</a>` : `<button class="login" data-action="login">${I("user-round")} Publisher login</button>`}</div>`;
  if (path === "read") {
    main.innerHTML = `<h2>Publication unavailable</h2><p>This publication may have been removed.</p><a class="btn" href="#home">Browse publications</a>`;
  } else if (path === "dashboard" && user) dashboard();
  else if (path === "body" && bodies[+id])
    listing(
      bodies[+id],
      issues.filter((v) => v.body === +id),
      `<a class="back" href="#student-bodies">${I("arrow-left")} Student bodies</a>`,
    );
  else if (path === "student-bodies") studentBodies();
  else if (path === "saved")
    listing(
      "Saved",
      issues.filter((v) => saved.includes(v.id)),
    );
  else listing("Publications", issues, featureBanner(featured));
  scrollTo(0, 0);
}
window.onhashchange = route;
route();
