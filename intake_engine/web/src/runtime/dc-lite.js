/* dc-lite — a ~150 line stand-in for the design tool's runtime.
 * It renders the approved template exactly as designed:
 *   {{ dotted.path }}            value lookup (no expressions)
 *   <sc-if value="{{x}}">        conditional
 *   <sc-for list="{{xs}}" as="x"> loop ($index available)
 *   sc-click / sc-input / ...    handlers returned from renderVals() (not on* attributes:
 *                                the page's Content-Security-Policy forbids inline handlers,
 *                                and the browser reports every on* attribute it parses)
 *   <sc-use tpl="id" with="{{o}}"> render another <template id="id"> with o's fields in scope
 * and gives Component the same API: this.state, setState(obj|fn), renderVals().
 * Re-renders patch the live DOM (morph) so focus, scroll, hover and <details> state survive.
 * You can keep this runtime, or port the template to your own framework (see docs/INTEGRATION.md). */
(function () {
  const SVG = 'http://www.w3.org/2000/svg';
  const EVT = { 'sc-click': 'click', 'sc-mouseenter': 'mouseenter', 'sc-mouseleave': 'mouseleave', 'sc-input': 'input', 'sc-change': 'change', 'sc-keydown': 'keydown' };

  class DCLogic {
    constructor(props) { this.props = props || {}; this.state = {}; this._queued = false; }
    setState(p) {
      const part = typeof p === 'function' ? p(this.state) : p;
      this.state = Object.assign({}, this.state, part);
      this.forceUpdate();
    }
    forceUpdate() {
      if (this._queued || !this._render) return;
      this._queued = true;
      Promise.resolve().then(() => { this._queued = false; this._render(); });
    }
  }

  function lookup(scope, path) {
    path = path.trim();
    if (path === 'true') return true;
    if (path === 'false') return false;
    if (path === 'null') return null;
    if (/^-?\d+(\.\d+)?$/.test(path)) return Number(path);
    return path.split('.').reduce((o, k) => (o == null ? o : o[k]), scope);
  }
  const WHOLE = /^\s*\{\{\s*([^}]+?)\s*\}\}\s*$/;
  function interp(str, scope) {
    const w = WHOLE.exec(str);
    if (w) return lookup(scope, w[1]);
    return str.replace(/\{\{\s*([^}]+?)\s*\}\}/g, (_, p) => { const v = lookup(scope, p); return v == null ? '' : v; });
  }

  function build(node, scope, parent, ns) {
    if (node.nodeType === 3) { parent.appendChild(document.createTextNode(interp(node.nodeValue, scope) ?? '')); return; }
    if (node.nodeType !== 1) return;
    const tag = node.tagName.toLowerCase();
    if (tag === 'sc-if') { if (lookup(scope, WHOLE.exec(node.getAttribute('value'))[1])) kids(node, scope, parent, ns); return; }
    if (tag === 'sc-for') {
      const list = lookup(scope, WHOLE.exec(node.getAttribute('list'))[1]) || [];
      const as = node.getAttribute('as');
      list.forEach((item, i) => kids(node, Object.assign({}, scope, { [as]: item, $index: i }), parent, ns));
      return;
    }
    if (tag === 'sc-use') {
      const tpl = document.getElementById(node.getAttribute('tpl'));
      const w = lookup(scope, WHOLE.exec(node.getAttribute('with'))[1]);
      if (tpl && w) tpl.content.childNodes.forEach(c => build(c, Object.assign({}, scope, w), parent, ns));
      return;
    }
    if (tag === 'helmet') return;
    const isSvg = tag === 'svg' || ns === SVG;
    const el = isSvg ? document.createElementNS(SVG, tag) : document.createElement(tag);
    el.__h = {}; el.__d = {};
    for (const a of node.attributes) {
      const name = a.name;
      if (name.startsWith('hint-')) continue;
      if (EVT[name]) { const fn = interp(a.value, scope); if (typeof fn === 'function') { el.__h[EVT[name]] = fn; bind(el, EVT[name]); } continue; }
      const v = interp(a.value, scope);
      if (name === 'checked') { el.checked = !!v; continue; }
      if (name === 'disabled') { if (v) el.setAttribute('disabled', ''); continue; }
      if (name === 'value' && (tag === 'input' || tag === 'select')) { el.value = v == null ? '' : v; el.setAttribute('value', el.value); continue; }
      if (v === false || v == null) continue;
      el.setAttribute(name, v);
    }
    kids(node, scope, el, isSvg ? SVG : null);
    parent.appendChild(el);
  }
  function kids(node, scope, parent, ns) { node.childNodes.forEach(c => build(c, scope, parent, ns)); }
  function bind(el, type) { el.__d[type] = 1; el.addEventListener(type, e => { const f = el.__h[type]; if (f) f(e); }); }

  function morph(a, b) {
    const keep = a.tagName === 'DETAILS' ? 'open' : null; // user-toggled disclosure state is kept
    for (const at of Array.from(a.attributes)) if (at.name !== keep && !b.hasAttribute(at.name)) a.removeAttribute(at.name);
    for (const at of Array.from(b.attributes)) if (at.name !== keep && a.getAttribute(at.name) !== at.value) a.setAttribute(at.name, at.value);
    a.__h = b.__h;
    for (const t in b.__h) if (!a.__d[t]) bind(a, t);
    if (a.tagName === 'INPUT' || a.tagName === 'SELECT') {
      if (a.type === 'checkbox') a.checked = b.checked;
      else if (a.value !== b.value && a.tagName === 'INPUT') a.value = b.value;
    }
    const ac = Array.from(a.childNodes), bc = Array.from(b.childNodes);
    const n = Math.max(ac.length, bc.length);
    for (let i = 0; i < n; i++) {
      const x = ac[i], y = bc[i];
      if (!y) { a.removeChild(x); continue; }
      if (!x) { a.appendChild(y); continue; }
      if (x.nodeType === 3 && y.nodeType === 3) { if (x.nodeValue !== y.nodeValue) x.nodeValue = y.nodeValue; }
      else if (x.nodeType === 1 && y.nodeType === 1 && x.tagName === y.tagName) morph(x, y);
      else a.replaceChild(y, x);
    }
  }

  function mount(rootEl, tplEl, Cls) {
    const inst = new Cls({});
    const render = () => {
      const scope = inst.renderVals();
      const next = document.createElement('div');
      tplEl.content.childNodes.forEach(c => build(c, scope, next, null));
      if (!rootEl.firstChild) { while (next.firstChild) rootEl.appendChild(next.firstChild); }
      else {
        // the template has one root element; morph it in place
        const live = rootEl.firstElementChild, fresh = next.firstElementChild;
        morph(live, fresh);
      }
      if (inst.componentDidUpdate) inst.componentDidUpdate();
    };
    inst._render = render;
    render();
    if (inst.componentDidMount) inst.componentDidMount();
    return inst;
  }
  window.DCLogic = DCLogic;
  window.DCLite = { mount };
})();
