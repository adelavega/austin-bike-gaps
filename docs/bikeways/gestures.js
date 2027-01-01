/* Move, zoom and tap for the bikeway maps. One finger scrolls the page while the whole map fits, and moves the map once zoomed in.
   view: {cx, cy, scale, home}. cx and cy are the center in map units (y grows north), scale is pixels per unit, home is the scale that fits. */
function mapGestures(canvas, view, draw, tap, max) {
  "use strict";
  const ptr = new Map();
  let from = null, moved = false;
  const at = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const near = () => view.scale > view.home * 1.02;
  const show = () => { canvas.style.touchAction = near() ? "none" : "pan-y"; canvas.style.cursor = near() ? "grab" : "default"; draw(); };
  const zoom = (f, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) => {
    const s = Math.min(max, Math.max(view.home, view.scale * f)), d = 1 / view.scale - 1 / s;
    view.cx += (x - canvas.clientWidth / 2) * d;
    view.cy -= (y - canvas.clientHeight / 2) * d;
    view.scale = s;
    if (!near()) { view.cx = view.x0; view.cy = view.y0; }
    show();
  };
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    from = at(e);
    if (!ptr.size) moved = false;
    ptr.set(e.pointerId, from);
    if (ptr.size > 1) moved = true;
  });
  canvas.addEventListener("pointermove", (e) => {
    const a = ptr.get(e.pointerId), q = at(e);
    if (!a) return;
    if (ptr.size === 1) {
      if (!near() || (!moved && Math.hypot(q[0] - from[0], q[1] - from[1]) < 7)) return;
      if (!moved) { moved = true; canvas.setPointerCapture(e.pointerId); }
      view.cx -= (q[0] - a[0]) / view.scale;
      view.cy += (q[1] - a[1]) / view.scale;
      draw();
    } else {
      const o = [...ptr].find((z) => z[0] !== e.pointerId)[1];
      const d0 = Math.hypot(a[0] - o[0], a[1] - o[1]), d1 = Math.hypot(q[0] - o[0], q[1] - o[1]);
      view.cx -= (q[0] - a[0]) / 2 / view.scale;
      view.cy += (q[1] - a[1]) / 2 / view.scale;
      zoom(d0 > 8 ? d1 / d0 : 1, (q[0] + o[0]) / 2, (q[1] + o[1]) / 2);
    }
    ptr.set(e.pointerId, q);
  });
  for (const n of ["pointerup", "pointercancel"]) addEventListener(n, (e) => ptr.delete(e.pointerId));
  canvas.addEventListener("touchmove", (e) => { if (e.cancelable && (e.touches.length > 1 || near())) e.preventDefault(); }, { passive: false });
  canvas.addEventListener("wheel", (e) => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); zoom(Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) * 0.01), ...at(e)); }, { passive: false });
  canvas.addEventListener("click", (e) => { if (!moved) tap(...at(e)); });
  return { zoom, show };
}
