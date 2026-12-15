const panelViews = new Map([
  ['tematy', 'topics'], ['czlonkowie', 'members'],
  ['profil', 'profile'], ['moj-profil', 'profile-edit'],
]);
export const targetSelector = [
  '[data-annotation-target]',
  '.question[data-question-id]',
  '.side-link[data-question-id]',
  '.acc-btn[id]',
  '.acc-item[data-question-id] .acc-body',
  '.acc-static[data-question-id]',
].join(', ');

export function currentPanelView() {
  if (!document.querySelector('.member-layout')) return 'welcome';
  const view = new URLSearchParams(location.search).get('widok');
  return panelViews.get(view) ?? 'members';
}

export function currentView() {
  return location.pathname === '/panel'
    ? `panel:${currentPanelView()}`
    : `faq:${location.hash.slice(1) || 'home'}`;
}

export function contextFor(element) {
  const question = element.dataset.annotationQuestion ?? element.closest('[data-question-id]')?.dataset.questionId;
  const panel = location.pathname === '/panel';
  const global = element.dataset.annotationTarget?.startsWith('page-');
  const view = panel ? currentPanelView() : (global ? 'home' : question ?? location.hash.slice(1));
  const target = element.dataset.annotationTarget
    ?? `faq:${question}:${element.matches('.acc-btn, .side-link') ? 'question' : 'answer'}`;
  return { view: `${panel ? 'panel' : 'faq'}:${view || 'home'}`, target };
}

export function visibleTargets() {
  return [...document.querySelectorAll(targetSelector)]
    .filter(element => element.getClientRects().length && getComputedStyle(element).visibility === 'visible'
      && !element.closest('[inert], [aria-hidden="true"], [data-annotation-private]'));
}

export function anchorKey({ view, target }) {
  return `${view}/${target}`;
}

export function anchorKeys(entry) {
  const parts = entry.target.startsWith('region|') ? entry.target.slice(7).split('|') : [anchorKey(entry)];
  const keys = parts[0].startsWith('@') ? parts.slice(1) : parts;
  return keys.map(key => key.replace(/^panel:(invites|access)\//, 'panel:members/'));
}

export function corners(start, end) {
  return { left: Math.min(start.x, end.x), top: Math.min(start.y, end.y),
    right: Math.max(start.x, end.x), bottom: Math.max(start.y, end.y) };
}

export function intersect(a, b) {
  const left = Math.max(a.left, b.left);
  const top = Math.max(a.top, b.top);
  const right = Math.min(a.right, b.right);
  const bottom = Math.min(a.bottom, b.bottom);
  return right > left && bottom > top ? { left, top, right, bottom, width: right - left, height: bottom - top } : null;
}

export function visibleRect(element) {
  let rect = intersect(element.getBoundingClientRect(), { left: 0, top: 0, right: innerWidth, bottom: innerHeight });
  for (let parent = element.parentElement; rect && parent && parent !== document.body; parent = parent.parentElement) {
    const { overflowX, overflowY } = getComputedStyle(parent);
    if (overflowX === 'visible' && overflowY === 'visible') continue;
    const clip = parent.getBoundingClientRect();
    rect = intersect(rect, {
      left: overflowX === 'visible' ? rect.left : clip.left,
      right: overflowX === 'visible' ? rect.right : clip.right,
      top: overflowY === 'visible' ? rect.top : clip.top,
      bottom: overflowY === 'visible' ? rect.bottom : clip.bottom,
    });
  }
  return rect;
}

export function regionAnchors(rect, targets = visibleTargets().map(element => [element, visibleRect(element)])) {
  const area = (rect.right - rect.left) * (rect.bottom - rect.top);
  const candidates = targets.filter(([, bounds]) => {
    const overlap = bounds && intersect(rect, bounds);
    return overlap && overlap.width * overlap.height >= .5 * Math.min(area, bounds.width * bounds.height);
  }).map(([element]) => element);
  return [...new Set(candidates
    .filter(element => !candidates.some(child => child !== element && element.contains(child)))
    .map(element => anchorKey(contextFor(element))))];
}

export function isSpace(target) {
  return target.startsWith('space|');
}

function spaceReference(name) {
  return (name === 'page' ? document.documentElement : document.querySelector(name))?.getBoundingClientRect();
}

export function rectangleReference(rect) {
  const name = ['main', 'header', 'page'].find(candidate => {
    const bounds = spaceReference(candidate);
    return bounds && rect.left >= bounds.left && rect.right <= bounds.right
      && rect.top >= bounds.top && rect.bottom <= bounds.bottom;
  }) ?? 'page';
  const bounds = spaceReference(name);
  const unit = (position, offset, size) => Math.round(Math.max(0, Math.min(1, (position - offset) / size)) * 10000);
  const coordinates = [unit(rect.left, bounds.left, bounds.width), unit(rect.top, bounds.top, bounds.height),
    unit(rect.right, bounds.left, bounds.width), unit(rect.bottom, bounds.top, bounds.height)];
  return { name, coordinates: coordinates.join(',') };
}

export function overlapsPrivateArea(rect) {
  return [...document.querySelectorAll('[data-annotation-private]')].some(element => {
    const bounds = visibleRect(element);
    return bounds && intersect(rect, bounds);
  });
}

function projectRectangle(name, coordinates) {
  if (!['main', 'header', 'page'].includes(name) || !/^\d{1,5}(,\d{1,5}){3}$/.test(coordinates)) return null;
  const bounds = spaceReference(name);
  if (!bounds?.width || !bounds.height) return null;
  const [left, top, right, bottom] = coordinates.split(',').map(value => Number(value) / 10000);
  return intersect({
    left: bounds.left + left * bounds.width, top: bounds.top + top * bounds.height,
    right: bounds.left + right * bounds.width, bottom: bounds.top + bottom * bounds.height,
  }, { left: 0, top: 0, right: innerWidth, bottom: innerHeight });
}

export function projectSpace(target, targets) {
  const [, name, coordinates] = target.split('|');
  const rect = projectRectangle(name, coordinates);
  return rect && rect.width >= 6 && rect.height >= 6 && !regionAnchors(rect, targets).length
    && !overlapsPrivateArea(rect) ? rect : null;
}

export function regionLayout() {
  const breakpoint = location.pathname === '/panel' ? 650 : 960;
  return matchMedia(`(max-width: ${breakpoint}px)`).matches ? 'mobile' : 'desktop';
}

export function projectRegion({ view, target }) {
  if (view !== currentView() || !target.startsWith('region|@')) return null;
  const [layout, name, coordinates] = target.slice(8).split('|', 1)[0].split('/');
  return layout === regionLayout() ? projectRectangle(name, coordinates) : null;
}
