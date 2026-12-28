// The TV remote (Android / Google TV): arrows move the focus to the nearest control in
// that direction, OK activates it, Back closes the topmost layer. One listener for every
// page; off everywhere but on TVs.
(() => {
  "use strict";

  const SF = window.SF;
  // The Android app adds "StreamFinderTV" to its user agent.
  SF.tv = /StreamFinderTV|Android TV|Google ?TV/i.test(navigator.userAgent);
  if (!SF.tv) return;
  document.documentElement.classList.add("is-tv");

  const DIRS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
  const REPEAT_EVERY = 110; // ms between moves while an arrow is held down
  const FOCUSABLE = "a[href], button, select, summary, textarea, input:not([type=hidden])";
  // Mouse helpers, links out of the app, and what the remote has its own button for.
  const SKIP =
    ".row-arrow, .wide-remove, .skip-link, .player-top button, .volume *, a[target=_blank]:not(.btn)";
  const $ = (id) => document.getElementById(id);
  const player = $("player");
  const ticks = (el) => el.matches("input[type=radio], input[type=checkbox]");
  const isText = (el) =>
    el.matches("textarea, input:not([type=radio], [type=checkbox], [type=range], [type=file], [type=submit])");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

  // ---------------------------------------------------------- where the focus may go

  // The topmost layer: nothing behind it can be reached.
  function scope() {
    const layer = document.querySelector(
      ".profile-sheet, #versions:not([hidden]), .player-menu:not([hidden])",
    );
    if (layer) return layer;
    // Open search suggestions: the field and its list, until one is chosen or Back.
    const suggest = $("suggest");
    if (suggest && !suggest.hidden && suggest.parentElement.contains(document.activeElement))
      return suggest.parentElement;
    if (!player || player.hidden) return document.body;
    const message = $("player-message");
    return !message.hidden && message.querySelector("button") ? message : player;
  }
  const usable = (el) =>
    !el.disabled &&
    !el.matches(SKIP) &&
    !el.closest("[inert]") &&
    el.checkVisibility({ visibilityProperty: true });
  const items = (root) => [...root.querySelectorAll(FOCUSABLE)].filter(usable);

  // Position in the page, not on the screen: the fixed header counts as the top of the page.
  function box(el) {
    const r = ((ticks(el) && el.closest("label")) || el).getBoundingClientRect();
    const y = el.closest(".nav") ? 0 : window.scrollY;
    return { left: r.left, right: r.right, top: r.top + y, bottom: r.bottom + y, x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2 + y };
  }
  const sameRow = (a, b) =>
    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) >
    0.3 * Math.min(a.bottom - a.top, b.bottom - b.top);
  const best = (list, score) =>
    list.reduce((win, one) => (!win || score(one) < score(win) ? one : win), null);

  function nearest(from, dir, list) {
    const a = box(from);
    const horizontal = dir === "left" || dir === "right";
    const sign = dir === "left" || dir === "up" ? -1 : 1;
    const strip = horizontal && from.closest(".row-track, .chips"); // a row ends at its end
    const boxes = list
      .filter((el) => el !== from && (!strip || strip.contains(el)))
      .map((el) => ({ el, b: box(el) }));
    if (horizontal)
      return best(
        boxes.filter(({ b }) => sameRow(a, b) && sign * (b.x - a.x) > 1),
        ({ b }) => sign * (b.x - a.x),
      )?.el;
    // Up / down: the closest row first, then what is closest sideways in it.
    const ahead = boxes.filter(({ b }) => !sameRow(a, b) && sign * (b.y - a.y) > 0);
    const first = best(ahead, ({ b }) => (sign > 0 ? b.top - a.bottom : a.top - b.bottom));
    if (!first) return null;
    return best(
      ahead.filter(({ b }) => sameRow(first.b, b)),
      ({ b }) => Math.max(0, b.left - a.right, a.left - b.right) * 1000 + Math.abs(b.x - a.x),
    ).el;
  }

  function focus(el, jump = false) {
    quiet(el);
    el.focus({ preventScroll: true });
    const behavior = jump || reducedMotion.matches ? "instant" : "smooth";
    const onPage = scope() === document.body;
    if (onPage && !el.closest(".row-track, .chips") && box(el).bottom < window.innerHeight * 0.95)
      window.scrollTo({ top: 0, behavior });
    else el.scrollIntoView({ block: "center", inline: "center", behavior });
  }

  // Where a layer or a page starts.
  function start(root) {
    const list = items(root);
    const pick = (selector) => list.find((el) => el.matches(selector));
    if (root.matches(".player-menu"))
      return pick("[aria-checked=true], [aria-current=true]") || pick(":not(.menu-close)");
    if (root.id === "versions") return pick(".btn-play"); // none while still searching
    if (root !== document.body) return list[0];
    const main = $("main");
    return (
      list.find((el) => main.contains(el) && el.matches(".btn-play")) ||
      list.find((el) => main.contains(el) && el.matches(".poster")) ||
      list.find((el) => main.contains(el)) ||
      list[0]
    );
  }

  // ---------------------------------------------------------- text fields

  // Passing over a field must not pop the keyboard up, so it is off while the focus
  // arrives. After that the WebView opens it on OK by itself (the page sees no key).
  document.addEventListener("focusin", ({ target }) => {
    if (target.matches("input, textarea") && isText(target))
      setTimeout(() => target.removeAttribute("inputmode"), 150);
  });
  const quiet = (el) => el.matches("input, textarea") && isText(el) && el.setAttribute("inputmode", "none");
  // Left and right move the caret until it is at the end of the text.
  const caretMoves = (el, dir) =>
    el.matches("input, textarea") && isText(el) &&
    (dir === "left" ? el.selectionStart > 0 : dir === "right" && el.selectionEnd < el.value.length);

  // ---------------------------------------------------------- keys

  const wake = () => player.dispatchEvent(new MouseEvent("mousemove"));
  let lastControl = null; // where Down returns to in the player

  function playerArrow(dir, active) {
    wake();
    const row = active.closest(".controls-row");
    if (row) {
      lastControl = active;
      if (dir === "up") player.focus({ preventScroll: true });
      else if (dir !== "down") nearest(active, dir, items(row))?.focus();
    } else if (dir === "left") $("ctl-back").click();
    else if (dir === "right") $("ctl-forward").click();
    else (lastControl && usable(lastControl) ? lastControl : items(player.querySelector(".controls-row"))[0])?.focus();
  }

  function arrow(dir, repeat) {
    const root = scope();
    const active = document.activeElement;
    if (root === player) return playerArrow(dir, active);
    const list = items(root);
    if (!list.includes(active)) {
      const first = start(root) || list[0];
      if (first) focus(first);
      return;
    }
    const next = nearest(active, dir, list);
    if (next) focus(next, repeat);
    else if (root === document.body && (dir === "up" || dir === "down"))
      // Nothing further to focus: still show the rest of the page.
      window.scrollBy({ top: (dir === "up" ? -0.6 : 0.6) * window.innerHeight, behavior: "smooth" });
  }

  function ok(active) {
    if (active.matches("input, textarea") && isText(active)) return false; // sends the form
    if (scope() === player && !active.closest("button")) {
      wake();
      $("ctl-play").click();
    } else if (active.matches("select")) active.showPicker();
    else if (ticks(active)) active.click();
    else return false; // links and buttons activate themselves
    return true;
  }

  const MEDIA = {
    MediaPlayPause: () => $("ctl-play").click(),
    MediaPlay: () => $("video").paused && $("ctl-play").click(),
    MediaPause: () => !$("video").paused && $("ctl-play").click(),
    MediaRewind: () => $("ctl-back").click(),
    MediaFastForward: () => $("ctl-forward").click(),
    MediaTrackNext: () => !$("next-btn").hidden && $("next-btn").click(),
    MediaStop: () => $("player-close").click(),
  };

  let lastMove = 0;
  function onKey(event) {
    const { key, repeat } = event;
    const active = document.activeElement || document.body;
    const dir = DIRS[key];
    const media = player && !player.hidden && MEDIA[key];
    if (media) {
      wake();
      if (!repeat || key === "MediaRewind" || key === "MediaFastForward") media();
      return true;
    }
    if (!dir && key !== "Enter") return false;
    if (dir && caretMoves(active, dir)) return false;
    if (dir && active.matches("input[type=range]") && (dir === "left" || dir === "right")) return false;
    if (!dir) return repeat || ok(active); // OK held down counts once
    if (repeat && event.timeStamp - lastMove < REPEAT_EVERY) return true;
    lastMove = event.timeStamp;
    arrow(dir, repeat);
    return true;
  }
  window.addEventListener(
    "keydown",
    (event) => {
      if (event.ctrlKey || event.altKey || event.metaKey || event.isComposing || !onKey(event)) return;
      event.preventDefault();
      event.stopPropagation();
    },
    true,
  );

  // Back, called by the Android app: true = handled here, "exit" = leave the app,
  // false = the previous page.
  SF.back = () => {
    const escape = (target) =>
      target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    const root = scope();
    if (root.matches(".nav-search")) {
      const field = root.querySelector("input");
      focus(field);
      escape(field);
      return true;
    }
    if (root === document.body) return location.pathname === "/" ? "exit" : false;
    escape(root.matches(".profile-sheet") ? root : document.body);
    return true;
  };

  // ---------------------------------------------------------- keep the focus alive

  // A layer that opens (or redraws its list) gets the focus, a closed one gives it back.
  let frame = 0;
  function settle() {
    frame = 0;
    const root = scope();
    if (root === document.body) return;
    const active = document.activeElement;
    if (root.contains(active) && (active === player || usable(active)) && active.matches(`${FOCUSABLE}, #player`)) return;
    if (root === player) {
      (lastControl && usable(lastControl) && !player.classList.contains("is-idle") ? lastControl : player).focus({ preventScroll: true });
      wake(); // an open menu stopped the countdown that hides the controls
    } else {
      if (active?.closest(".controls-row")) lastControl = active;
      const first = start(root);
      if (first) focus(first, true);
    }
  }
  new MutationObserver(() => (frame ||= requestAnimationFrame(settle))).observe(document.body, {
    subtree: true,
    childList: true,
    attributeFilter: ["hidden"],
  });
  // Faded controls don't keep the focus: OK would press a button nobody sees.
  if (player)
    new MutationObserver(() => {
      if (player.classList.contains("is-idle") && document.activeElement?.closest(".controls-row"))
        player.focus({ preventScroll: true });
    }).observe(player, { attributeFilter: ["class"] });

  // Every page starts with something focused; after Back it is the link one left through.
  const KEY = `streamfinder.focus:${location.pathname}${location.search}`;
  window.addEventListener("pagehide", () => {
    const href = document.activeElement?.getAttribute("href");
    if (href) sessionStorage.setItem(KEY, href);
  });
  function begin() {
    if (scope() !== document.body || items(document.body).includes(document.activeElement)) return;
    const back = performance.getEntriesByType("navigation")[0]?.type === "back_forward";
    const href = back && sessionStorage.getItem(KEY);
    const left = href && items($("main")).find((el) => el.getAttribute("href") === href);
    const first = left || start(document.body);
    if (first) focus(first, true);
  }
  // Once the other scripts have run, not only after the last image; again for late rows.
  document.addEventListener("DOMContentLoaded", begin);
  window.addEventListener("load", begin);
})();
