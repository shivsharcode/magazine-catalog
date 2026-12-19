const PAGES_AHEAD = 10;

// Keep the displayed spread in place while the incoming images decode.
export function createBook(stage, issue) {
  let revision = 0,
    current,
    animation,
    preload;
  const pages = new Map();
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const url = (p, size) => "/issue/" + issue.id + "/" + p + "?size=" + size;
  function image(p, size, priority) {
    const src = url(p, size);
    let entry = pages.get(src);
    if (!entry) {
      const img = new Image();
      img.fetchPriority = priority;
      img.alt = "Page " + p;
      img.src = src;
      entry = { p, size, img, ready: img.decode() };
      pages.set(src, entry);
      entry.ready.catch(() => {
        if (pages.get(src) === entry) pages.delete(src);
      });
    }
    entry.img.fetchPriority = priority;
    return entry;
  }

  function discardWhere(test) {
    for (const [src, entry] of pages) {
      if (!test(entry)) continue;
      pages.delete(src);
      if (!entry.img.complete) entry.img.removeAttribute("src");
    }
  }

  function pausePreload() {
    clearTimeout(preload);
    preload = null;
  }

  function schedulePreload() {
    pausePreload();
    if (document.hidden) {
      discardWhere(({ img }) => !img.complete && img.fetchPriority === "low");
      return;
    }
    if (!current || current.request !== revision || current.zoom !== 1) return;
    const { end, double } = current;
    const last = Math.min(issue.pages, end + PAGES_AHEAD);
    if (end >= last || navigator.connection?.saveData) return;

    // Wait for each spread to decode before asking the server for another.
    const step = double ? 2 : 1;
    const timer = setTimeout(async () => {
      for (let p = end + 1; p <= last; p += step) {
        if (
          preload !== timer ||
          !stage.isConnected ||
          document.hidden ||
          navigator.connection?.saveData
        ) return;
        try {
          const batch = [image(p, "screen", "low").ready];
          if (double && p < last) batch.push(image(p + 1, "screen", "low").ready);
          await Promise.all(batch);
        } catch {
          // A cancelled or unavailable page can be retried on demand.
          return;
        }
      }
    }, 70);
    preload = timer;
  }
  document.addEventListener("visibilitychange", schedulePreload);

  function stop() {
    ++revision;
    pausePreload();
    animation?.();
    stage.removeAttribute("aria-busy");
    stage.querySelector(".reader-error")?.remove();
    return revision;
  }

  function destroy() {
    stop();
    document.removeEventListener("visibilitychange", schedulePreload);
    discardWhere(() => true);
    current = null;
  }

  function thumbnails() {
    stop();
    discardWhere(({ img }) => !img.complete);
    current = null;
    stage.className = "thumbs";
    stage.innerHTML = Array.from(
      { length: issue.pages },
      (_, j) =>
        `<button data-page="${j + 1}"><img loading="lazy" src="${url(j + 1, "thumb")}" alt="">${j + 1}</button>`,
    ).join("");
  }

  async function show(page, end, double, zoom, direction = 0) {
    const request = stop();
    const size = zoom > 1 ? "full" : "screen";
    const list = page === end ? [page] : [page, end];
    // Keep the previous spread and reuse in-flight pages on a forward turn.
    const first = zoom === 1 ? page - 2 : page;
    const last = zoom === 1 ? end + PAGES_AHEAD : end;
    discardWhere(({ p, size: cachedSize, img }) =>
      cachedSize !== size || p < first || p > last || (p < page && !img.complete)
    );
    const incoming = list.map((p) => image(p, size, "high"));
    stage.setAttribute("aria-busy", "true");

    try {
      await Promise.all(incoming.map((e) => e.ready));
    } catch {
      if (revision !== request || !stage.isConnected) return;
      stage.removeAttribute("aria-busy");
      const button = document.createElement("button");
      button.className = "reader-error";
      button.textContent = "Page unavailable · Retry";
      button.onclick = () => show(page, end, double, zoom, direction);
      stage.append(button);
      return;
    }
    if (revision !== request || !stage.isConnected) return;
    const next = document.createElement("div");
    next.className = "spread";
    next.style.width = next.style.height = 100 * zoom + "%";
    const old = current;
    const flip =
      old &&
      direction &&
      !reduced.matches &&
      zoom === 1 &&
      old.zoom === 1 &&
      old.double === double &&
      (direction > 0 ? page === old.end + 1 : end === old.page - 1);
    const before =
      flip && [...old.node.children].map((i) => i.getBoundingClientRect());
    next.append(...incoming.map((e) => e.img));
    stage.className = "";
    stage.replaceChildren(next);
    stage.scrollTo(0, 0);
    stage.removeAttribute("aria-busy");
    current = { node: next, page, end, double, zoom, request };
    if (flip) animate(old.node, before, next, direction);
    schedulePreload();
  }

  // Turn the outgoing leaf around the binding, with the incoming
  // recto on its reverse. Move the binding for centered single pages.
  function animate(old, before, next, dir) {
    const forward = dir > 0;
    const outgoing = forward ? before.length - 1 : 0;
    const incoming = forward ? 0 : next.children.length - 1;
    const from = before[outgoing],
      to = next.children[incoming].getBoundingClientRect();
    if (!from.width || !to.width) return;
    const bounds = stage.getBoundingClientRect();
    // With one visible page there is no opposite half to land on.
    // Peel the outgoing page off the top of the next one.
    if (before.length === 1 && next.children.length === 1) {
      const sheet = old.firstElementChild.cloneNode();
      sheet.setAttribute("aria-hidden", "true");
      Object.assign(sheet.style, {
        position: "absolute",
        left: from.left - bounds.left + "px",
        top: from.top - bounds.top + "px",
        width: from.width + "px",
        height: from.height + "px",
        transformOrigin: forward ? "left" : "right",
        pointerEvents: "none",
        backfaceVisibility: "hidden",
        boxShadow: "0 0 22px #0006",
      });
      stage.append(sheet);
      const motion = sheet.animate(
        [
          {
            transform: "perspective(1600px) rotateY(0deg)",
            filter: "brightness(1)",
          },
          {
            transform: "perspective(1600px) rotateY(" + -dir * 96 + "deg)",
            filter: "brightness(.65)",
          },
        ],
        { duration: 390, easing: "ease-in-out", fill: "both" },
      );
      animation = motion.onfinish = () => {
        animation = null;
        motion.onfinish = null;
        motion.cancel();
        sheet.remove();
      };
      return;
    }
    const layer = document.createElement("div");
    layer.className = "page-turn";
    layer.setAttribute("aria-hidden", "true");
    const leaf = document.createElement("div");
    leaf.className = "leaf";
    const original = old.children[outgoing];
    const reveal = next.children[incoming];
    const reverse = reveal.cloneNode();
    leaf.append(original, reverse);
    reveal.style.visibility = "hidden";
    layer.append(leaf);
    stage.append(layer);
    const timing = {
      duration: 480,
      easing: "cubic-bezier(.33,.03,.23,1)",
      fill: "both",
    };
    const pivot = forward ? "left" : "right";
    leaf.style.transformOrigin = pivot + " center";
    const bind = (r, right) => (right ? r.right : r.left) - bounds.left;
    const a = bind(from, !forward),
      b = bind(to, forward);
    const width = from.width,
      height = from.height;
    Object.assign(leaf.style, {
      width: width + "px",
      height: height + "px",
      left: (forward ? 0 : -width) + "px",
    });
    const pose = (x, y, angle, sx, sy) =>
      `translate3d(${x}px,${y - bounds.top}px,0) rotateY(${angle}deg) scale(${sx},${sy})`;
    const motion = leaf.animate(
      [
        { transform: pose(a, from.top, 0, 1, 1) },
        {
          transform: pose(
            b,
            to.top,
            -180 * dir,
            to.width / width,
            to.height / height,
          ),
        },
      ],
      timing,
    );
    if (old.children.length) {
      const still = old.firstElementChild.cloneNode(),
        rect = before[1 - outgoing];
      Object.assign(still.style, {
        position: "absolute",
        left: rect.left - bounds.left + "px",
        top: rect.top - bounds.top + "px",
        width: rect.width + "px",
        height: rect.height + "px",
      });
      layer.prepend(still);
      still.animate(
        [{ opacity: 1 }, { opacity: 1, offset: 0.48 }, { opacity: 0 }],
        timing,
      );
    }
    let opening;
    if (before.length === 1) {
      const underneath = next.children[1 - incoming];
      opening = underneath.animate(
        [{ opacity: 0 }, { opacity: 1, offset: 0.55 }, { opacity: 1 }],
        timing,
      );
    }
    const shadows = [original, reverse].map((face) =>
      face.animate(
        [
          { filter: "brightness(1)" },
          { filter: "brightness(.72)", offset: 0.48 },
          { filter: "brightness(1)" },
        ],
        timing,
      ),
    );
    animation = motion.onfinish = () => {
      animation = null;
      motion.onfinish = null;
      motion.cancel();
      opening?.cancel();
      shadows.forEach((effect) => effect.cancel());
      reveal.style.visibility = "";
      layer.remove();
    };
  }
  return { show, thumbnails, destroy };
}
