const state = {
  aiProviders: [], insights: {}, insightsBusy: false,
  step: 0, meta: null, suggestions: null, platforms: new Set(), locations: [],
  authenticated: false, authConfigured: false, authMode: 'signup', estimate: null,
  projectId: null, plan: null, scanId: null, scanTimer: null, scanKey: null,
  apifyConnected: false, retryRun: false, hydrating: false, saveTimer: null,
  savePromise: null, itemOffset: 0, report: null, reportScanId: null, reportTab: 'brands',
  items: [], scans: [], plans: []
};
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const QUICK = ['blinkit','zepto','instamart'];
const SPARK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4z"/></svg>';
const TRASH = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></svg>';
async function api(url, body, method = body ? 'POST' : 'GET') {
  const response = await fetch(url, {
    method,
    credentials: 'same-origin',
    headers: body ? {'Content-Type':'application/json'} : {},
    body: body ? JSON.stringify(body) : undefined
  });
  let data = {};
  try { data = await response.json(); } catch {}
  if (!response.ok) {
    const error = Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong. Please try again.');
    error.code = data.code || ''; error.status = response.status; throw error;
  }
  return data;
}
function toast(message) {
  const el = $('#toast'); el.textContent = message; el.classList.add('show');
  clearTimeout(window.toastTimer); window.toastTimer = setTimeout(() => el.classList.remove('show'), 4200);
}
function platformName(id) { return ({blinkit:'Blinkit', zepto:'Zepto', instamart:'Instamart', amazon:'Amazon', flipkart:'Flipkart'})[id] || id; }
function pfTile(id, small = false) { return `<span class="pf pf-${esc(id)}${small ? ' sm' : ''}" aria-hidden="true">${esc(platformName(id)[0] || '?')}</span>`; }
function brandColor(name) {
  const palette = ['#1f6b4f','#2f8a63','#4f7a3a','#8a5a10','#9b3d2a','#3d5a8a','#6b4f8a','#2a6f7a'];
  let hash = 0; for (const c of String(name)) hash = (hash * 31 + c.charCodeAt(0)) >>> 0;
  return palette[hash % palette.length];
}
function showDashboard() {
  $('#workspace').hidden = false; $('#wizard').hidden = true;
  $('#workspace-guest').hidden = state.authenticated;
  $('#workspace-home').hidden = !state.authenticated;
  $('#plan-detail').hidden = true; document.body.classList.remove('results-wide', 'in-wizard');
  paintRail(-1);
}
function showWizard() {
  $('#workspace').hidden = true; $('#wizard').hidden = false;
  document.body.classList.remove('results-wide'); document.body.classList.add('in-wizard');
  paintStep();
}
function paintRail(step) {
  $$('#rail li').forEach((el, index) => { el.classList.toggle('active', index === step); el.classList.toggle('done', step >= 0 && index < step); });
}
function openAuth(mode = 'signup', message = '') {
  state.authMode = mode;
  const signup = mode === 'signup';
  $('#auth-title').textContent = signup ? 'Create your account.' : 'Welcome back.';
  $('#auth-description').textContent = signup ? 'Takes a few seconds. Your research and Apify connection stay private to you.' : 'Sign in to pick up your saved research.';
  $('#auth-submit').textContent = signup ? 'Create account' : 'Sign in';
  $('#auth-mode').textContent = signup ? 'Already have an account? Sign in' : 'New to Scoutwise? Create account';
  $('#auth-password').autocomplete = signup ? 'new-password' : 'current-password';
  $('#auth-password-hint').textContent = signup ? 'at least 8 characters' : '';
  $('#auth-result').innerHTML = message;
  if (!$('#auth-email').value) $('#auth-email').value = localStorage.getItem('scoutwise:email') || '';
  if (!$('#auth-dialog').open) $('#auth-dialog').showModal();
  (($('#auth-email').value && !signup) ? $('#auth-password') : $('#auth-email')).focus();
}
function authNotice(kind, text) { return `<div class="notice ${kind}">${text}</div>`; }
function checkAuthFields() {
  const email = $('#auth-email'), password = $('#auth-password');
  email.classList.remove('invalid'); password.classList.remove('invalid');
  const value = email.value.trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value)) { email.classList.add('invalid'); email.focus(); return 'Enter a valid email address, like you@company.com.'; }
  if (password.value.length < 8) { password.classList.add('invalid'); password.focus(); return 'Use a password of at least 8 characters.'; }
  return '';
}
async function signedIn(message) {
  state.authenticated = true; $('#signin').textContent = 'My research';
  if ($('#auth-dialog').open) $('#auth-dialog').close();
  $('#auth-password').value = '';
  toast(message); await loadWorkspace();
}
function paintStep() {
  $$('.step').forEach((el, index) => el.classList.toggle('active', index === state.step));
  $('#step-count').textContent = `Step ${state.step + 1} of 4`;
  $('#progress-label').textContent = ['Your product','Search phrases','Marketplaces & areas','Cost and run'][state.step];
  $('#progress-fill').style.width = `${(state.step + 1) * 25}%`;
  paintRail(state.step);
  if (state.step === 3) loadEstimate();
}
function selectedQueries() { return $$('#phrases input:checked').map(el => el.value); }
function selectedSegments() { return $$('#segments input:checked').map(el => el.value); }
function phraseChip(value, checked) { return `<label class="phrase"><input type="checkbox" value="${esc(value)}" ${checked ? 'checked' : ''}><span>${esc(value)}</span></label>`; }
function suggestionMarkup(data) {
  const ai = data.source === 'ai';
  const brands = data.competitor_brands || [], refinements = data.refinements || [];
  return `<div class="suggest-head"><span class="category-tag">${esc(data.category_family || 'Suggested category')}</span>${ai ? `<span class="source-tag">${SPARK}Suggested by Scoutwise AI</span>` : (data.source ? '<span class="source-tag plain">Built-in suggestions</span>' : '')}</div>
    <p class="suggestion-note">${esc(data.summary || 'Review and edit these suggestions.')}</p>
    ${refinements.length ? `<div class="refine" id="refine"><span>Did you mean something narrower?</span>${refinements.map(item => `<button type="button" data-refine="${esc(item)}">${esc(item)}</button>`).join('')}</div>` : ''}
    <h3>Search phrases <small>Pick up to 10. Each is searched on every marketplace.</small></h3>
    <div class="phrase-list" id="phrases">${(data.search_phrases || []).map((item, index) => phraseChip(item, index < 5)).join('')}</div>
    <label class="field-label" for="custom-phrase">Add your own phrase</label>
    <div class="inline-form"><input id="custom-phrase" class="text-input" placeholder="e.g. low sugar breakfast bar"><button type="button" class="outline" id="add-phrase">Add</button></div>
    ${brands.length ? `<h3>Brands you’ll likely see <small>${ai ? 'Scoutwise AI’s guess; the scan shows the real list' : ''}</small></h3><div class="brand-row">${brands.map(item => `<span><i style="background:${brandColor(item)}">${esc(item[0] || '?')}</i>${esc(item)}</span>`).join('')}</div>` : ''}
    <details class="more"><summary>Segments and what to compare</summary>
      <h3>Product segments <small>Saved with your plan for reference</small></h3>
      <div class="check-list" id="segments">${(data.suggested_segments || []).map((item, index) => `<label class="check-row"><input type="checkbox" value="${esc(item)}" ${index < 3 ? 'checked' : ''}><span>${esc(item)}</span></label>`).join('')}</div>
      <h3>Worth comparing</h3><div class="attribute-row">${(data.comparison_attributes || []).map(item => `<span>${esc(item)}</span>`).join('')}</div>
    </details>
    <p class="disclaimer">${esc(data.note || 'Suggestions are starting points, not evidence of demand.')}</p>`;
}
function wireSuggestions() {
  restoreSuggestionsHandlers();
  $('#custom-phrase')?.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); $('#add-phrase').click(); } });
  $('#phrases')?.addEventListener('change', event => {
    if (event.target.checked && $('#phrases').querySelectorAll('input:checked').length > 10) {
      event.target.checked = false; toast('Choose up to 10 search phrases.');
    }
  });
  $$('[data-refine]').forEach(button => button.onclick = () => { $('#product').value = button.dataset.refine; loadSuggestions(); });
}
async function loadSuggestions() {
  const product = $('#product').value.trim();
  if (product.length < 2) { $('#product').focus(); toast('Add a little more about the product first.'); return false; }
  state.step = 1; paintStep();
  $('#suggestion-area').innerHTML = `<div class="skeleton">${state.aiProviders.length ? 'Scoutwise AI is working out what shoppers search for' : 'Finding useful categories and search phrases'} “${esc(product)}”…</div>`;
  try {
    state.suggestions = await api('/api/suggestions', {product, industry:$('#industry').value.trim(), audience:$('#audience').value.trim()});
    $('#suggestion-area').innerHTML = suggestionMarkup(state.suggestions);
    wireSuggestions();
    scheduleDraftSave(); return true;
  } catch (error) { toast(error.message); return false; }
}
function getCityGroups() {
  const data = state.meta?.locations || [];
  return Array.isArray(data) ? data : Object.entries(data).map(([id, value]) => ({id, name:value.name || cityLabel(id), localities:value.localities || []}));
}
function cityLabel(id) {
  return String(id).split('_').map(word => word.length <= 3 ? word.toUpperCase() : word[0].toUpperCase() + word.slice(1)).join(' ').replace(/^Delhi NCR$/, 'Delhi NCR');
}
function loadCityOptions() {
  const groups = getCityGroups(), city = $('#city');
  city.innerHTML = groups.map(group => `<option value="${esc(group.id || group.name)}">${esc(group.name || group.id)}</option>`).join('');
  city.onchange = () => { loadLocalityOptions(); scheduleDraftSave(); }; loadLocalityOptions();
}
function loadLocalityOptions() {
  const groups = getCityGroups();
  const group = groups.find(item => (item.id || item.name) === $('#city').value) || groups[0];
  $('#locality').innerHTML = (group?.localities || []).map(item => `<option value="${esc(JSON.stringify({...item, city:item.city || group.name}))}">${esc(item.name)}</option>`).join('');
}
function addLocation(location) {
  if (state.locations.some(item => item.name === location.name && item.city === location.city)) return;
  if (state.locations.length >= 10) { toast('Choose up to 10 localities.'); return; }
  state.locations.push(location); drawLocations(); scheduleDraftSave();
}
function drawLocations() {
  const target = $('#selected-locations');
  target.innerHTML = state.locations.map((location, index) => `<span class="chip">${esc(location.name)}, ${esc(location.city)} <button type="button" aria-label="Remove ${esc(location.name)}" data-remove="${index}">×</button></span>`).join('');
  target.querySelectorAll('[data-remove]').forEach(button => button.onclick = () => { state.locations.splice(+button.dataset.remove, 1); drawLocations(); scheduleDraftSave(); });
}
function drawPlatforms() {
  $('#platforms').innerHTML = state.meta.platforms.map(platform => `<label class="platform-card"><input type="checkbox" value="${esc(platform.id)}" ${QUICK.includes(platform.id) ? 'checked' : ''}>${pfTile(platform.id)}<span><b>${esc(platformName(platform.id) || platform.name)}</b><small>${esc(platform.scope === 'national' ? 'All of India' : 'By locality')}</small></span></label>`).join('');
  $('#platforms').onchange = () => {
    state.platforms = new Set($$('#platforms input:checked').map(item => item.value));
    $('#location-block').hidden = ![...state.platforms].some(item => QUICK.includes(item));
    scheduleDraftSave();
  };
}
async function loadEstimate() {
  const phrases = selectedQueries(), platforms = $$('#platforms input:checked').map(item => item.value);
  if (!phrases.length || !platforms.length) {
    $('#estimate-card').innerHTML = '<div class="notice warn">Select at least one marketplace and one search phrase to see an estimate.</div>';
    $('#create-plan').disabled = true; return;
  }
  $('#estimate-card').innerHTML = '<div class="skeleton">Calculating your estimate…</div>';
  try {
    const result = await api('/api/estimate', {platforms, queries:phrases, locations:state.locations, max_items_per_query:+$('#depth').value, spend_cap_usd:+$('#budget').value});
    state.estimate = result;
    const margin = Math.round((Number(result.buffer_factor || 1.5) - 1) * 100);
    $('#estimate-card').innerHTML = `<div class="estimate-top"><div><small>ESTIMATED APIFY COST</small><strong>$${Number(result.estimated_cost_usd).toFixed(2)}</strong><span>Up to $${Number(result.buffered_estimate_usd).toFixed(2)} with a ${margin}% safety margin. Your budget is checked against that figure.</span></div><div class="budget-state ${result.within_cap ? 'ok' : 'over'}">${result.within_cap ? '✓ Within' : 'Over'} your $${Number(result.spend_cap_usd).toFixed(2)} budget</div></div>
      <div class="estimate-lines">${result.platforms.map(platform => `<div><span class="pl">${pfTile(platform.platform)}<span>${esc(platformName(platform.platform))}<small>${platform.queries} phrase${platform.queries === 1 ? '' : 's'} × ${platform.locations} ${platform.scope === 'national' ? 'national search' : `area${platform.locations === 1 ? '' : 's'}`} · up to ${platform.estimated_results} products · ${platform.actor_runs} run${platform.actor_runs === 1 ? '' : 's'}${platform.price_verified ? '' : ' · price unconfirmed'}</small></span></span><b>$${Number(platform.estimated_cost_usd).toFixed(2)}</b></div>`).join('')}</div>
      <p class="estimate-note">${esc(result.cost_basis)} ${esc(result.coverage_note)}</p>${(result.issues || []).length ? `<div class="notice warn"><span>Fix these before running: ${(result.issues || []).map(esc).join(' ')}</span></div>` : ''}${!result.within_cap ? '<div class="notice warn">Try fewer localities, fewer phrases, or fewer products per search to bring the estimate under budget.</div>' : ''}`;
    $('#create-plan').disabled = !result.within_cap || result.ready === false;
  } catch (error) { $('#estimate-card').innerHTML = `<div class="notice warn">${esc(error.message)}</div>`; $('#create-plan').disabled = true; }
}
function currentPlanPayload() {
  const product = $('#product').value.trim();
  const platforms = $$('#platforms input:checked').map(item => item.value);
  const queries = selectedQueries();
  return {
    name: product || state.plan?.name || 'New market research',
    brief: {product, industry:$('#industry').value.trim(), audience:$('#audience').value.trim()},
    scope: {
      category_family: state.suggestions?.category_family || '',
      segments: selectedSegments(), queries,
      suggested_segments: state.suggestions?.suggested_segments || [],
      search_phrases: [...new Set([...(state.suggestions?.search_phrases || []), ...queries])],
      suggestions: state.suggestions,
      platforms, locations:state.locations,
      max_items_per_query:+$('#depth').value || 20,
      spend_cap_usd:+$('#budget').value || 5,
      estimate:state.estimate, current_step:state.step
    }
  };
}
function scheduleDraftSave() {
  if (!state.projectId || state.hydrating || !state.authenticated) return;
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(() => persistDraft().catch(error => toast(`Draft not saved: ${error.message}`)), 800);
}
async function persistDraft() {
  if (!state.projectId || state.hydrating) return;
  clearTimeout(state.saveTimer); state.saveTimer = null;
  if (state.savePromise) await state.savePromise;
  const body = currentPlanPayload();
  state.savePromise = api(`/api/plans/${state.projectId}`, body, 'PUT');
  try {
    await state.savePromise;
    state.plan = {...state.plan, ...body, updated_at:new Date().toISOString()};
    return true;
  } finally { state.savePromise = null; }
}
async function flushDraft() {
  if (state.saveTimer || state.savePromise) return persistDraft();
  return state.projectId ? persistDraft() : false;
}
function statusLabel(value) {
  return ({draft:'Draft',ready:'Ready',running:'Running',queued:'Queued',completed:'Complete',succeeded:'Complete',partial:'Partial',failed:'Failed'})[value] || 'Draft';
}
function relativeDate(value) {
  if (!value) return '';
  // Compare calendar days in the viewer's time zone, not 24-hour spans.
  const date = new Date(value), now = new Date();
  if (Number.isNaN(date.getTime())) return '';
  const dayStart = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((dayStart(now) - dayStart(date)) / 86400000);
  const time = date.toLocaleTimeString([], {hour:'numeric', minute:'2-digit'});
  if (days <= 0) return `Today, ${time}`;
  if (days === 1) return `Yesterday, ${time}`;
  return date.toLocaleDateString([], {day:'numeric', month:'short', ...(date.getFullYear() === now.getFullYear() ? {} : {year:'numeric'})});
}
function renderPlanList(plans) {
  state.plans = plans;
  const list = $('#plan-list');
  const newCard = '<button type="button" class="new-card" id="new-card"><i>+</i>Start new research</button>';
  if (!plans.length) {
    list.innerHTML = `<div class="empty-plans"><b>No research yet</b>Start with any product, like “chips”. Scoutwise suggests what to search, shows the cost, then scans the marketplaces for you.</div>${newCard}`;
  } else {
    list.innerHTML = plans.map(plan => {
      const product = plan.brief?.product || plan.name || 'Untitled research';
      const scope = plan.scope || {}, platforms = scope.platforms || [], locations = scope.locations || [];
      const meta = [scope.queries?.length ? `${scope.queries.length} search phrase${scope.queries.length === 1 ? '' : 's'}` : 'Not set up yet', locations.length ? `${locations[0].name}${locations.length > 1 ? ` +${locations.length - 1}` : ''}` : (platforms.length ? 'National' : '')].filter(Boolean).join(' · ');
      return `<article class="plan-card"><button type="button" class="plan-open" data-plan="${esc(plan.id)}" aria-label="Open ${esc(product)}"></button>
        <div class="plan-top"><div><h3>${esc(product)}</h3><div class="meta">${esc(meta)}</div></div><span class="status-pill ${esc(plan.lifecycle_status || 'draft')}">${esc(statusLabel(plan.lifecycle_status))}</span></div>
        <div class="plan-foot"><span class="pf-stack">${platforms.map(id => pfTile(id, true)).join('')}</span><span class="plan-date">${esc(relativeDate(plan.updated_at))}</span><button type="button" class="plan-delete" data-delete="${esc(plan.id)}" aria-label="Delete ${esc(product)}" title="Delete">${TRASH}</button></div></article>`;
    }).join('') + newCard;
  }
  list.querySelectorAll('[data-plan]').forEach(button => button.onclick = () => openPlan(button.dataset.plan));
  list.querySelectorAll('[data-delete]').forEach(button => button.onclick = event => {
    event.stopPropagation();
    const plan = plans.find(item => item.id === button.dataset.delete);
    confirmDelete(button.dataset.delete, plan?.brief?.product || plan?.name || 'this research');
  });
  $('#new-card').onclick = () => $('#new-research').click();
}
function confirmDelete(projectId, name) {
  const dialog = $('#confirm-dialog');
  $('#confirm-title').textContent = `Delete “${name}”?`;
  const running = projectId === state.projectId && state.scans.some(scan => ['queued','running'].includes(scan.status));
  $('#confirm-text').textContent = `This removes the plan, every scan and all saved products. It can’t be undone.${running ? ' A scan is still running; Scoutwise will try to stop it on Apify.' : ''}`;
  dialog.returnValue = '';
  dialog.onclose = async () => {
    if (dialog.returnValue !== 'delete') return;
    try {
      const result = await api(`/api/plans/${projectId}`, undefined, 'DELETE');
      if (state.projectId === projectId) { clearTimeout(state.scanTimer); state.scanTimer = null; state.projectId = null; state.plan = null; state.scanId = null; }
      toast(result.active_runs && result.stopped_runs < result.active_runs ? 'Research deleted. A running Apify scan could not be stopped; check your Apify console.' : 'Research deleted.');
      await loadWorkspace();
    } catch (error) { toast(error.message); }
  };
  dialog.showModal();
}
async function loadWorkspace() {
  showDashboard();
  if (!state.authenticated) return;
  try {
    const [data, connection] = await Promise.all([api('/api/plans'), api('/api/apify/status')]);
    setApifyConnected(connection.connected, connection.connected ? `Connected to ${connection.account_label || 'your Apify account'}.` : 'Connect your Apify account before launching a scan.');
    renderPlanList(data.plans || []);
  } catch (error) { toast(error.message); }
}
function setApifyConnected(connected, message) {
  state.apifyConnected = connected;
  $('#apify-status').textContent = message;
  $('.connect-box').classList.toggle('ok', connected);
  $('#connect-apify').textContent = connected ? 'Reconnect' : 'Connect Apify';
  $('#detail-connect-apify').hidden = connected;
}
async function createDraft() {
  const body = {name:'New market research', brief:{product:'', industry:'', audience:''}, scope:{platforms:[], queries:[], locations:[], max_items_per_query:20, spend_cap_usd:5, current_step:0}};
  const result = await api('/api/plans', body);
  state.projectId = result.id; state.plan = {...body, id:result.id}; state.step = 0; state.suggestions = null; state.locations = []; state.estimate = null; state.scanId = null;
  clearWizard(); showWizard(); setTimeout(() => $('#product').focus(), 50);
}
function clearWizard() {
  state.hydrating = true;
  $('#product').value = ''; $('#industry').value = ''; $('#audience').value = '';
  $('#suggestion-area').innerHTML = '<div class="skeleton">Your suggestions will appear here.</div>';
  state.locations = []; drawLocations(); $('#budget').value = '5'; $('#depth').value = '20';
  $('#platforms').querySelectorAll('input').forEach(input => { input.checked = QUICK.includes(input.value); });
  state.platforms = new Set($$('#platforms input:checked').map(input => input.value));
  $('#location-block').hidden = false; state.hydrating = false;
}
function restorePlan(plan) {
  state.hydrating = true;
  state.projectId = plan.id; state.plan = plan;
  const brief = plan.brief || {}, scope = plan.scope || {};
  $('#product').value = brief.product || ''; $('#industry').value = brief.industry || ''; $('#audience').value = brief.audience || '';
  const saved = scope.suggestions || {
    category_family:scope.category_family || 'Suggested category',
    suggested_segments:scope.suggested_segments || scope.segments || [],
    search_phrases:scope.search_phrases || scope.queries || [],
    comparison_attributes:[], summary:'Your saved research scope.', note:'Edit these suggestions before running the scan.'
  };
  // Phrases the user added by hand live only in scope.queries; keep them visible.
  state.suggestions = {...saved, search_phrases:[...new Set([...(saved.search_phrases || []), ...(scope.queries || [])])]};
  $('#suggestion-area').innerHTML = suggestionMarkup(state.suggestions);
  const segmentSet = new Set(scope.segments || []), querySet = new Set(scope.queries || []);
  $('#segments').querySelectorAll('input').forEach(input => input.checked = segmentSet.has(input.value));
  $('#phrases').querySelectorAll('input').forEach(input => input.checked = querySet.has(input.value));
  wireSuggestions();
  state.locations = scope.locations || []; drawLocations();
  const selectedPlatforms = new Set(scope.platforms || []);
  $('#platforms').querySelectorAll('input').forEach(input => input.checked = selectedPlatforms.has(input.value));
  state.platforms = selectedPlatforms;
  $('#location-block').hidden = ![...selectedPlatforms].some(item => QUICK.includes(item));
  $('#depth').value = String(scope.max_items_per_query || 20); $('#budget').value = String(scope.spend_cap_usd || scope.estimate?.spend_cap_usd || 5);
  state.estimate = scope.estimate || null; state.step = Math.min(Math.max(Number(scope.current_step || 0), 0), 3);
  state.hydrating = false;
}
async function openPlan(projectId) {
  clearTimeout(state.scanTimer); state.scanTimer = null;
  try {
    const data = await api(`/api/plans/${projectId}`);
    state.plan = data.plan; state.projectId = projectId; state.scans = data.scans || [];
    $('#wizard').hidden = true; $('#workspace').hidden = false; $('#workspace-guest').hidden = true;
    $('#workspace-home').hidden = true; $('#plan-detail').hidden = false;
    document.body.classList.remove('in-wizard'); document.body.classList.add('results-wide');
    window.scrollTo({top: 0, behavior: 'smooth'});
    $('#detail-name').textContent = data.plan.brief?.product || data.plan.name;
    const scope = data.plan.scope || {}, queries = scope.queries || [], locations = scope.locations || [];
    $('#detail-summary').textContent = `${(scope.platforms || []).map(platformName).join(', ') || 'No marketplaces yet'} · ${queries.length} search phrase${queries.length === 1 ? '' : 's'}${queries.length ? ` (${queries.slice(0, 3).join(', ')}${queries.length > 3 ? '…' : ''})` : ''} · ${locations.length ? locations.map(place => place.name).join(', ') : 'no localities'}`;
    drawScanList();
    $('#scan-results').hidden = true;
    if (state.scans.length) openScan(state.scans[0].id);
    else $('#scan-list').innerHTML = '<div class="result-empty">Your plan is saved. Press “Run new scan” when you’re ready, or edit the plan first.</div>';
  } catch (error) { toast(error.message); }
}
function drawScanList() {
  const scans = state.scans;
  if (scans.length < 2) { $('#scan-list').innerHTML = ''; return; }
  $('#scan-list').innerHTML = `<small>Scans</small>${scans.map(scan => `<button type="button" class="scan-chip ${scan.id === state.scanId ? 'active' : ''}" data-scan="${esc(scan.id)}"><i class="${esc(scan.status)}"></i>${esc(relativeDate(scan.created_at))} · ${esc(statusLabel(scan.status))}</button>`).join('')}`;
  $('#scan-list').querySelectorAll('[data-scan]').forEach(button => button.onclick = () => openScan(button.dataset.scan));
}
function money(value) {
  if (value === null || value === undefined || value === '') return '—';
  const number = Number(value);
  return Number.isFinite(number) ? `₹${number.toLocaleString('en-IN', {maximumFractionDigits:2})}` : String(value);
}
function productLink(url) {
  try { const parsed = new URL(url); return parsed.protocol === 'https:' ? parsed.href : ''; } catch { return ''; }
}
function imageTag(url, cls = '') {
  const safe = productLink(url);
  return safe ? `<img class="${cls}" src="${esc(safe)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : '';
}
function itemCoverage(item) {
  const fields = item.normalized || {}, local = item.run_scope?.location;
  return fields.location_raw ? fields.location_raw : Array.isArray(local) ? local.map(place => `${place.name}, ${place.city}`).join(' · ') : local ? `${local.name}, ${local.city}` : 'National';
}
function runCards(runs) {
  if (!runs.length) return '';
  return `<div class="run-strip">${runs.map(run => {
    const detail = run.status === 'succeeded' ? `${run.item_count || 0} products${run.actual_cost_usd ? ` · $${Number(run.actual_cost_usd).toFixed(2)}` : ''}` : run.status === 'failed' ? 'Did not finish' : (run.item_count ? `${run.item_count} products so far` : 'Searching…');
    return `<div class="run-card ${esc(run.status)}">${pfTile(run.platform)}<span><b>${esc(platformName(run.platform))}</b><small>${esc(detail)}</small></span><span class="status-pill ${esc(run.status)}">${esc(statusLabel(run.status))}</span></div>`;
  }).join('')}</div>`;
}
function sameList(a = [], b = []) {
  const norm = list => list.map(value => String(value).trim().toLowerCase()).sort().join('|');
  return norm(a) === norm(b);
}
function scanScopeLine(scan) {
  // A scan keeps the brief it ran with; the plan above may have been edited since.
  const scope = scan.scope || {}, queries = scope.queries || [], places = (scope.locations || []).map(place => place.name).filter(Boolean);
  if (!scope.product && !queries.length) return '';
  const plan = state.plan || {}, planScope = plan.scope || {};
  const edited = String(scope.product || '').trim().toLowerCase() !== String(plan.brief?.product || '').trim().toLowerCase()
    || !sameList(queries, planScope.queries) || !sameList(scope.platforms, planScope.platforms)
    || !sameList(places, (planScope.locations || []).map(place => place.name));
  const searched = `${scope.product ? `“${scope.product}”` : 'This scan'} · ${queries.length} search phrase${queries.length === 1 ? '' : 's'}${queries.length ? ` (${queries.slice(0, 3).join(', ')}${queries.length > 3 ? '…' : ''})` : ''} · ${places.length ? places.join(', ') : 'national'}`;
  const line = `<div class="scan-scope"><b>This scan searched:</b> ${esc(searched)}</div>`;
  return edited ? `${line}<div class="notice warn">This scan ran before the plan was edited, so its results are for the setup listed here, not the current plan. Press “Run new scan” to search the current plan.</div>` : line;
}
function renderScan(data, append = false) {
  const target = $('#scan-results'); target.hidden = false;
  const scan = data.scan;
  state.items = data.offset === 0 ? (data.items || []) : state.items;
  const stateText = data.active ? 'Scanning the marketplaces. Results appear here as each Apify run finishes.' : (data.item_count ? '' : 'The selected actors finished without returning products.');
  const errorRuns = data.runs.filter(run => run.error_message);
  const items = data.items || [];
  const resultRows = items.map(item => {
    const fields = item.normalized || {};
    const name = fields.product_name_raw || fields.title || 'Product';
    const url = productLink(item.source_url);
    return `<tr><td>${esc(platformName(item.platform))}</td><td>${esc(itemCoverage(item))}</td><td>${imageTag(fields.image_url, 'thumb')}${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)}</a>` : esc(name)}</td><td>${esc(fields.brand_raw || '—')}</td><td>${esc(fields.pack_size_raw || '—')}</td><td><b>${esc(money(fields.price_raw))}</b></td><td>${esc(money(fields.mrp_raw))}</td><td>${esc(fields.rating_raw ?? '—')}</td><td>${esc(fields.stock_status_raw ?? '—')}</td></tr>`;
  }).join('');
  const table = items.length ? `<div class="results-wrap"><table class="results-table"><thead><tr><th>Platform</th><th>Coverage</th><th>Product</th><th>Brand</th><th>Pack</th><th>Price</th><th>MRP</th><th>Rating</th><th>Stock</th></tr></thead><tbody>${resultRows}</tbody></table></div>` : `<div class="result-empty">${esc(stateText || 'No products to show yet.')}</div>`;
  const errors = errorRuns.length ? `<ul class="run-errors">${errorRuns.map(run => `<li><b>${esc(platformName(run.platform))}:</b> ${esc(run.error_message)} ${run.actor_run_id ? `<a href="https://console.apify.com/actors/runs/${esc(run.actor_run_id)}" target="_blank" rel="noopener noreferrer">Open Apify run</a>` : ''}</li>`).join('')}</ul>` : '';
  const nextOffset = data.offset + items.length;
  const more = data.items_total > nextOffset ? `<button class="outline" id="load-more" type="button">Load more results</button>` : '';
  const canCompare = !data.active && data.items_total > 0;
  const exportLink = data.items_total > 0 ? `<a class="outline export-link" href="/api/scans/${esc(scan.id)}/export.csv" download>Download CSV</a>` : '';
  const when = relativeDate(state.scans.find(item => item.id === scan.id)?.created_at);
  target.innerHTML = `<div class="results-head"><h3>Scan results <span class="status-pill ${esc(scan.status)}">${esc(statusLabel(scan.status))}</span></h3>${exportLink}</div><div class="scan-summary">${stateText ? `${esc(stateText)} ` : ''}${when ? `${esc(when)} · ` : ''}${data.item_count} products saved · estimated $${Number(scan.estimate?.estimated_cost_usd || 0).toFixed(2)} · actual Apify charge so far $${Number(data.actual_cost_usd || 0).toFixed(2)}</div>${scanScopeLine(scan)}${runCards(data.runs)}${errors}<div id="report-area"></div><div id="rows-area">${table}<div class="actions">${data.items_total > 0 ? `<span class="action-note">Showing ${Math.min(nextOffset, data.items_total)} of ${data.items_total} saved products</span>` : '<span></span>'}${more}</div></div>`;
  if (canCompare) loadReport(scan.id);
  const loadMore = $('#load-more');
  if (loadMore) loadMore.onclick = async () => { state.itemOffset = nextOffset; await refreshScan(false); };
  if (data.active) {
    clearTimeout(state.scanTimer); state.scanTimer = setTimeout(() => refreshScan(false), 5000);
  } else { clearTimeout(state.scanTimer); state.scanTimer = null; }
}
async function loadReport(scanId) {
  const area = $('#report-area'); if (!area) return;
  if (state.reportScanId === scanId && state.report) { renderReport(); return; }
  area.innerHTML = '<div class="skeleton">Building the competitor price comparison…</div>';
  try {
    const report = await api(`/api/scans/${scanId}/report`);
    if (state.scanId !== scanId) return;
    state.report = report; state.reportScanId = scanId; renderReport();
  } catch (error) { area.innerHTML = `<div class="notice warn">${esc(error.message)}</div>`; }
}
function pct(value) { return value === null || value === undefined ? '—' : `${Number(value).toLocaleString('en-IN', {maximumFractionDigits:1})}%`; }
function linked(text, url) { const safe = productLink(url); return safe ? `<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : esc(text); }
function discountOf(fields) {
  const price = Number(fields.price_raw), mrp = Number(fields.mrp_raw);
  return price > 0 && mrp > price ? Math.round(100 * (mrp - price) / mrp) : 0;
}
function productCards() {
  const priced = state.items.filter(item => Number(item.normalized?.price_raw) > 0);
  if (!priced.length) return '';
  const seen = new Set();
  const picks = [...priced].sort((a, b) => discountOf(b.normalized) - discountOf(a.normalized) || Number(a.normalized.price_raw) - Number(b.normalized.price_raw))
    .filter(item => { const key = `${item.normalized.product_name_raw}|${item.normalized.pack_size_raw}`; if (seen.has(key)) return false; seen.add(key); return true; }).slice(0, 8);
  const top = discountOf(picks[0].normalized) > 0;
  return `<div class="section-title"><h4>${top ? 'Biggest discounts in this scan' : 'Lowest prices in this scan'}</h4><small>From the first ${state.items.length} products loaded</small></div><div class="product-grid">${picks.map(item => {
    const f = item.normalized, off = discountOf(f), url = productLink(item.source_url), tag = url ? 'a' : 'div';
    return `<${tag} class="product-card"${url ? ` href="${esc(url)}" target="_blank" rel="noopener noreferrer"` : ''}><div class="product-img">${imageTag(f.image_url)}<span class="ph" aria-hidden="true">${esc((f.brand_raw || f.product_name_raw || '?')[0])}</span>${pfTile(item.platform, true)}${off ? `<span class="off">${off}% off</span>` : ''}</div><div class="brand">${esc(f.brand_raw || 'Unbranded')}</div><div class="name">${esc(f.product_name_raw || 'Product')}</div><div class="pack">${esc(f.pack_size_raw || '')}${f.pack_size_raw ? ' · ' : ''}${esc(itemCoverage(item).split(',')[0])}</div><div class="price-row"><strong>${esc(money(f.price_raw))}</strong>${off ? `<s>${esc(money(f.mrp_raw))}</s>` : ''}</div></${tag}>`;
  }).join('')}</div>`;
}
function brandChart(report) {
  const brands = [...report.brands].filter(b => b.min_price !== null && b.max_price !== null).sort((a, b) => b.listings - a.listings).slice(0, 8);
  if (brands.length < 2) return '';
  const top = Math.max(...brands.map(b => b.max_price)) || 1, x = v => `${Math.max(0, Math.min(100, 100 * v / top))}%`;
  return `<div class="section-title"><h4>Where each brand prices</h4><small>Top ${brands.length} brands by number of listings</small></div><div class="brand-chart">${brands.map(b => `<div class="bar-row"><span class="bname" title="${esc(b.brand)}">${esc(b.brand)}<small>${b.listings} listing${b.listings === 1 ? '' : 's'}</small></span><span class="bar-track" role="img" aria-label="${esc(b.brand)}: ${esc(money(b.min_price))} to ${esc(money(b.max_price))}, median ${esc(money(b.median_price))}"><span class="range" style="left:${x(b.min_price)};width:calc(${x(b.max_price)} - ${x(b.min_price)} + 2px)"></span><span class="dot" style="left:${x(b.median_price)}"></span></span><span class="bval">${esc(money(b.median_price))}<small>median</small></span></div>`).join('')}</div><div class="chart-legend"><span><i></i>Lowest to highest price</span><span><i class="d"></i>Median price</span><span>Scale ₹0 – ${esc(money(top))}</span></div>`;
}
function renderReport() {
  const area = $('#report-area'), report = state.report; if (!area || !report) return;
  const s = report.summary, tab = state.reportTab;
  const tabs = [['brands', `Brands (${report.brands_total})`], ['markets', `By platform & area (${report.markets.length})`], ['gaps', `Price gaps (${report.price_gaps_total})`], ['rows', 'All products']];
  const weighted = report.markets.filter(m => m.median_discount_pct !== null && m.median_discount_pct !== undefined);
  const listings = weighted.reduce((sum, m) => sum + m.listings, 0);
  const discount = listings ? weighted.reduce((sum, m) => sum + m.median_discount_pct * m.listings, 0) / listings : null;
  const kpis = `<div class="kpis"><div><small>Products priced</small><b>${s.priced_rows}</b><span>of ${s.rows} found</span></div><div><small>Brands</small><b>${s.brands}</b><span>on ${esc(s.platforms.map(platformName).join(', '))}</span></div><div><small>Median price</small><b>${esc(money(s.median_price))}</b><span>${esc(money(s.min_price))} – ${esc(money(s.max_price))}</span></div><div><small>Typical discount</small><b>${esc(pct(discount === null ? null : Math.round(discount)))}</b><span>median off MRP${s.localities.length ? ` · ${esc(s.localities.length)} area${s.localities.length === 1 ? '' : 's'}` : ''}</span></div></div>`;
  let body = '';
  if (tab === 'brands') {
    body = report.brands.length ? `<div class="results-wrap"><table class="results-table"><thead><tr><th>Brand</th><th>Listings</th><th>Platforms</th><th>Lowest</th><th>Median</th><th>Highest</th><th>Median off MRP</th><th>Unit price</th><th>Rating</th><th>In stock</th></tr></thead><tbody>${report.brands.map(b => `<tr><td><b>${esc(b.brand)}</b>${b.inferred ? ' <small class="muted-tag" title="Read from the product title; the actor returned no brand">inferred</small>' : ''}</td><td>${b.listings}<small class="cell-sub">${b.localities} area${b.localities === 1 ? '' : 's'}</small></td><td>${esc(b.platforms.map(platformName).join(', '))}</td><td>${esc(money(b.min_price))}</td><td><b>${esc(money(b.median_price))}</b></td><td>${esc(money(b.max_price))}</td><td>${esc(pct(b.median_discount_pct))}</td><td>${b.median_unit_price === null ? '—' : `${esc(money(b.median_unit_price))}<small class="cell-sub">${esc(b.unit_basis)}</small>`}</td><td>${esc(b.avg_rating ?? '—')}</td><td>${esc(pct(b.in_stock_pct))}</td></tr>`).join('')}</tbody></table></div>` : '<div class="result-empty">No priced products to compare yet.</div>';
  } else if (tab === 'markets') {
    body = `<div class="results-wrap"><table class="results-table"><thead><tr><th>Platform</th><th>Locality</th><th>Listings</th><th>Brands</th><th>Median price</th><th>Median off MRP</th><th>In stock</th><th>Cheapest listing</th></tr></thead><tbody>${report.markets.map(m => `<tr><td>${esc(platformName(m.platform))}</td><td>${esc(m.locality)}</td><td>${m.listings}</td><td>${m.brands}</td><td><b>${esc(money(m.median_price))}</b></td><td>${esc(pct(m.median_discount_pct))}</td><td>${esc(pct(m.in_stock_pct))}</td><td>${m.cheapest ? `${linked(m.cheapest.product, m.cheapest.url)}<small class="cell-sub">${esc(m.cheapest.brand)} · ${esc(money(m.cheapest.price))}</small>` : '—'}</td></tr>`).join('')}</tbody></table></div>`;
  } else if (tab === 'gaps') {
    body = report.price_gaps.length ? `<div class="gap-list">${report.price_gaps.map(g => `<article class="gap-card"><div class="gap-head"><div><b>${esc(g.product)}</b><small>${esc(g.brand)}${g.pack ? ` · ${esc(g.pack)}` : ''}${g.cross_platform ? ' · across platforms' : ' · across localities'}</small></div><span class="gap-spread">${esc(money(g.spread))} <small>(${esc(pct(g.spread_pct))})</small></span></div><div class="gap-offers">${g.offers.map(o => `<div class="gap-offer"><span>${esc(platformName(o.platform))} · ${esc(o.locality)}${o.in_stock === false ? ' <small class="muted-tag">out of stock</small>' : ''}</span><i style="--w:${g.max_price > g.min_price ? Math.round(12 + 88 * (o.price - g.min_price) / (g.max_price - g.min_price)) : 100}%"></i><b>${linked(money(o.price), o.url)}</b></div>`).join('')}</div></article>`).join('')}</div>` : `<div class="result-empty">${s.price_parity ? `${s.price_parity} matched product${s.price_parity === 1 ? ' had' : 's had'} the same price everywhere it was found. ` : ''}No product showed a price difference across platforms or localities with a matching name and pack size. Add localities or platforms to compare more of the same products.</div>`;
    if (report.price_gaps.length && s.price_parity) body += `<p class="estimate-note">${s.price_parity} more matched product${s.price_parity === 1 ? ' had' : 's had'} the same price everywhere it was found.</p>`;
  }
  area.innerHTML = `${kpis}${insightsCard()}${productCards()}${brandChart(report)}<div class="report-tabs" role="tablist">${tabs.map(([id, label]) => `<button type="button" role="tab" aria-selected="${tab === id}" class="${tab === id ? 'active' : ''}" data-tab="${id}">${esc(label)}</button>`).join('')}</div>${body}${tab !== 'rows' ? `<p class="estimate-note" style="margin-top:12px">${report.notes.map(esc).join(' ')}${report.truncated ? ' Only the first 10,000 rows are included.' : ''}</p>` : ''}`;
  $('#rows-area').hidden = tab !== 'rows';
  area.querySelectorAll('[data-tab]').forEach(button => button.onclick = () => { state.reportTab = button.dataset.tab; renderReport(); });
  const analyse = $('#run-insights'); if (analyse) analyse.onclick = runInsights;
}
function insightsCard() {
  if (!state.aiProviders.length) return '';
  const id = state.reportScanId, result = state.insights[id];
  const icon = `<span class="spark">${SPARK}</span>`;
  if (!result) return `<section class="insights-card">${icon}<div class="ai-body"><small>Scoutwise AI</small><p>Get a plain-English read of this scan: who is cheapest, where the price gaps are, and ideas to test. It reads only the comparison figures, never your account.</p></div><button type="button" class="outline" id="run-insights" ${state.insightsBusy ? 'disabled' : ''}>${state.insightsBusy ? 'Analysing…' : 'Analyse with Scoutwise AI'}</button></section>`;
  if (result.error) return `<section class="insights-card">${icon}<div class="ai-body"><small>Scoutwise AI</small><p class="notice warn">${esc(result.error)}</p></div><button type="button" class="outline" id="run-insights">Try again</button></section>`;
  const list = (title, items) => items && items.length ? `<section><h4>${title}</h4><ul>${items.map(item => `<li>${esc(item)}</li>`).join('')}</ul></section>` : '';
  return `<section class="insights-card done"><div class="ai-top">${icon}<div class="ai-body"><small>Scoutwise AI · based on ${result.based_on_rows} priced products</small><p class="insights-headline">${esc(result.headline)}</p></div></div><div class="insight-cols">${list('What the data shows', result.findings)}${list('Ideas to test', result.opportunities)}${list('Keep in mind', result.watch_outs)}</div><p class="ai-note">AI-generated from the figures in this report. Check the tables and product links before acting on it.</p></section>`;
}
async function runInsights() {
  const id = state.reportScanId; if (!id || state.insightsBusy) return;
  state.insightsBusy = true; renderReport();
  try { state.insights[id] = await api(`/api/scans/${id}/insights`, {}); }
  catch (error) { state.insights[id] = {error: error.message}; }
  finally { state.insightsBusy = false; if (state.reportScanId === id) renderReport(); }
}
async function openScan(scanId) {
  state.scanId = scanId; state.itemOffset = 0; state.reportTab = 'brands'; $('#scan-results').hidden = false;
  if (state.reportScanId !== scanId) { state.report = null; state.reportScanId = null; }
  drawScanList();
  $('#scan-results').innerHTML = '<div class="skeleton">Checking Apify run status and loading saved results…</div>';
  await refreshScan(false);
}
async function refreshScan(append = false) {
  if (!state.scanId) return;
  try {
    const data = await api(`/api/scans/${state.scanId}?offset=${state.itemOffset}&limit=200`);
    const known = state.scans.find(item => item.id === data.scan.id);
    if (known && known.status !== data.scan.status) { known.status = data.scan.status; drawScanList(); }
    renderScan(data, append);
  } catch (error) {
    $('#scan-results').innerHTML = `<div class="notice warn">${esc(error.message)}</div>`;
    clearTimeout(state.scanTimer); state.scanTimer = setTimeout(() => refreshScan(false), 10000);
  }
}
async function startScan(button, idleLabel) {
  if (!state.apifyConnected) { state.retryRun = true; $('#apify-dialog').showModal(); return; }
  if (button) { button.disabled = true; button.textContent = 'Starting scan…'; }
  try {
    if (!state.scanKey) state.scanKey = crypto.randomUUID();
    const result = await api(`/api/plans/${state.projectId}/scans`, {idempotency_key:state.scanKey});
    state.scanKey = null; state.plan = {...state.plan, lifecycle_status:'running'};
    toast(result.started ? `Scan started on ${result.started} marketplace${result.started === 1 ? '' : 's'}.` : 'Apify could not start any actor jobs. Check the run details below.');
    await openPlan(state.projectId);
  } catch (error) {
    toast(error.message);
    if (error.message.toLowerCase().includes('connect your apify')) { state.retryRun = true; $('#apify-dialog').showModal(); }
  } finally { if (button) { button.disabled = false; button.innerHTML = idleLabel; } }
}
async function beginScan() {
  if (!state.authenticated) { openAuth('signup'); return; }
  if (!state.projectId) { toast('Start a research plan first.'); return; }
  if (state.saveTimer || state.savePromise) await flushDraft();
  await startScan($('#create-plan'), 'Save plan &amp; run scan <span>→</span>');
}
async function connectApify(event) {
  event.preventDefault(); const button = $('#validate-token'); button.disabled = true; button.textContent = 'Checking…'; $('#apify-result').textContent = '';
  try {
    const result = await api('/api/apify/validate', {token:$('#apify-token').value});
    $('#apify-result').innerHTML = `<div class="notice success">Connected to ${esc(result.account_name)}. ${esc(result.message)}</div>`;
    $('#apify-token').value = ''; setApifyConnected(Boolean(result.saved), result.message);
    $('#apify-dialog').close(); toast(result.saved ? 'Apify connected and saved securely.' : 'Token validated. Sign in to save it.');
    if (state.retryRun && result.saved) { state.retryRun = false; setTimeout($('#wizard').hidden ? () => startScan($('#run-plan'), 'Run new scan <span>→</span>') : beginScan, 0); }
  } catch (error) { $('#apify-result').innerHTML = `<div class="notice warn">${esc(error.message)}</div>`; }
  finally { button.disabled = false; button.textContent = 'Validate token'; }
}
function restoreSuggestionsHandlers() {
  const add = $('#add-phrase');
  if (!add) return;
  add.onclick = () => {
    const input = $('#custom-phrase'), value = input.value.trim(); if (!value) return;
    const wrap = $('#phrases');
    if ([...wrap.querySelectorAll('input')].some(item => item.value.toLowerCase() === value.toLowerCase())) { toast('That phrase is already in the list.'); return; }
    if (wrap.querySelectorAll('input:checked').length >= 10) { toast('Choose up to 10 search phrases.'); return; }
    wrap.insertAdjacentHTML('beforeend', phraseChip(value, true)); input.value = ''; scheduleDraftSave();
  };
}
function restorePlanIntoWizard(plan) {
  restorePlan(plan); showWizard();
}
async function finishEmailConfirmation() {
  if (window.location.pathname !== '/auth/callback') return;
  const params = new URLSearchParams(window.location.hash.slice(1));
  const query = new URLSearchParams(window.location.search);
  for (const key of ['access_token', 'refresh_token', 'error_description', 'error']) {
    if (!params.has(key) && query.has(key)) params.set(key, query.get(key));
  }
  const error = params.get('error_description') || params.get('error');
  const access = params.get('access_token'), refresh = params.get('refresh_token');
  history.replaceState(null, '', '/auth/callback');
  history.replaceState(null, '', '/');
  if (error || !access || !refresh) {
    // Links expire after an hour and work once; some mail apps open them first to scan them.
    // The account is often confirmed anyway, so the kindest next step is the sign-in form.
    state.pendingAuth = authNotice('info', error
      ? 'That confirmation link has expired or was already used. Try signing in below. If that doesn’t work, choose “Create account” again for a fresh link.'
      : 'Your email is confirmed. Sign in to continue.');
    return;
  }
  try { await api('/api/auth/session', {access_token:access, refresh_token:refresh}); state.welcome = 'Email confirmed. You’re signed in.'; }
  catch (problem) { state.pendingAuth = authNotice('info', esc(problem.message)); }
}
async function boot() {
  try {
    // Load everything at once; the email-callback exchange must finish before the session check.
    const metaRequest = api('/api/meta'), integrationsRequest = api('/api/integrations');
    await finishEmailConfirmation();
    const [meta, session, integrations] = await Promise.all([metaRequest, api('/api/session'), integrationsRequest]);
    state.meta = meta; loadCityOptions(); drawPlatforms();
    state.authenticated = session.authenticated; state.authConfigured = session.auth_configured;
    $('#signin').textContent = session.authenticated ? 'My research' : 'Sign in';
    if (!session.auth_configured) $('#signin').title = 'Supabase Auth is not configured yet';
    const providers = integrations.ai_providers || []; state.aiProviders = providers;
    $('#integration-note').textContent = providers.length ? 'Scoutwise AI is on. It suggests shopper search phrases and likely brands for your product. If it’s busy, built-in suggestions are used instead.' : 'Suggestions use Scoutwise’s built-in category templates.';
    showDashboard();
    if (state.authenticated) { if (state.welcome) toast(state.welcome); await loadWorkspace(); }
    else if (state.pendingAuth) openAuth('login', state.pendingAuth);
  } catch { toast('Could not load your workspace. Refresh the page to try again.'); }
}

$$('[data-next]').forEach(button => button.onclick = async () => {
  if (state.step === 0) { await loadSuggestions(); return; }
  if (state.step === 1) {
    if (!selectedQueries().length) { toast('Choose at least one search phrase.'); return; }
    state.step = 2; paintStep(); await flushDraft(); return;
  }
  if (state.step === 2) {
    const selected = $$('#platforms input:checked').map(input => input.value);
    if (!selected.length) { toast('Choose at least one marketplace.'); return; }
    if (selected.some(item => QUICK.includes(item)) && !state.locations.length) { toast('Add at least one locality for Blinkit, Zepto or Instamart.'); return; }
    state.step = 3; paintStep(); await flushDraft();
  }
});
$$('[data-back]').forEach(button => button.onclick = () => { state.step = Math.max(0, state.step - 1); paintStep(); scheduleDraftSave(); });
$$('[data-example]').forEach(button => button.onclick = () => { $('#product').value = button.dataset.example; scheduleDraftSave(); loadSuggestions(); });
$('#product').addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); loadSuggestions(); } });
$('#add-location').onclick = () => { try { addLocation(JSON.parse($('#locality').value)); } catch {} };
$$('[data-pick]').forEach(button => button.onclick = () => {
  const count = +button.dataset.pick;
  for (const group of getCityGroups()) for (const location of group.localities || []) {
    if (state.locations.length >= count) break;
    addLocation({...location, city:location.city || group.name});
  }
});
$('#depth').onchange = () => { loadEstimate(); scheduleDraftSave(); };
$('#budget').oninput = () => { clearTimeout(window.budgetTimer); window.budgetTimer = setTimeout(() => { loadEstimate(); scheduleDraftSave(); }, 250); };
$('#wizard-form').addEventListener('input', scheduleDraftSave);
$('#wizard-form').addEventListener('change', scheduleDraftSave);
$('#workspace-auth').onclick = () => openAuth('signup');
$('#new-research').onclick = async () => {
  if (!state.authenticated) { openAuth('signup'); return; }
  try { await createDraft(); } catch (error) { toast(error.message); }
};
$('#signin').onclick = () => state.authenticated ? loadWorkspace() : openAuth('login');
$('#signout').onclick = async () => {
  try { await api('/api/auth/logout', {}); state.authenticated = false; state.projectId = null; $('#signin').textContent = 'Sign in'; showDashboard(); toast('Signed out.'); }
  catch (error) { toast(error.message); }
};
$('#auth-mode').onclick = () => openAuth(state.authMode === 'signup' ? 'login' : 'signup');
$('#auth-close').onclick = () => $('#auth-dialog').close();
$('#auth-show').onclick = () => {
  const input = $('#auth-password'), show = input.type === 'password';
  input.type = show ? 'text' : 'password';
  $('#auth-show').textContent = show ? 'Hide' : 'Show';
  $('#auth-show').setAttribute('aria-pressed', String(show)); $('#auth-show').setAttribute('aria-label', show ? 'Hide password' : 'Show password');
};
$('#auth-result').addEventListener('click', event => {
  const target = event.target.closest('[data-auth-mode]');
  if (target) openAuth(target.dataset.authMode);
});
$('#auth-form').onsubmit = async event => {
  event.preventDefault();
  const problem = checkAuthFields();
  if (problem) { $('#auth-result').innerHTML = authNotice('warn', esc(problem)); return; }
  const button = $('#auth-submit'), signup = state.authMode === 'signup';
  const email = $('#auth-email').value.trim().toLowerCase();
  button.disabled = true; button.innerHTML = `<span class="spin" aria-hidden="true"></span>${signup ? 'Creating your account…' : 'Signing in…'}`;
  $('#auth-result').innerHTML = '';
  try {
    const result = await api(`/api/auth/${state.authMode}`, {email, password:$('#auth-password').value});
    localStorage.setItem('scoutwise:email', email);
    if (result.confirmation_required) {
      $('#auth-result').innerHTML = authNotice('success', `<span><strong>Almost there.</strong> We sent a confirmation link to <strong>${esc(email)}</strong>. Open it on this device and you'll come straight back here, signed in. Already confirmed? <button type="button" class="link-btn" data-auth-mode="login">Sign in</button></span>`);
      return;
    }
    await signedIn(result.existing ? 'You already had an account, so we signed you in.' : signup ? 'Your account is ready. Start your first research.' : 'Welcome back.');
  } catch (error) {
    if (error.code === 'user_already_exists' && signup) {
      openAuth('login', authNotice('info', 'You already have an account with this email. Enter your password to sign in.'));
      $('#auth-password').value = ''; $('#auth-password').focus();
    } else if (error.code === 'invalid_credentials' && !signup) {
      $('#auth-result').innerHTML = authNotice('warn', `<span>${esc(error.message.replace(/ Check them, or create an account if you're new\.$/, ''))} Check them, or <button type="button" class="link-btn" data-auth-mode="signup">create an account</button>.</span>`);
    } else {
      $('#auth-result').innerHTML = authNotice('warn', esc(error.message));
    }
  } finally { button.disabled = false; button.textContent = state.authMode === 'signup' ? 'Create account' : 'Sign in'; }
};
$('#create-plan').onclick = beginScan;
$('#save-draft').onclick = async () => { try { await flushDraft(); await loadWorkspace(); toast('Draft saved. You can continue later.'); } catch (error) { toast(error.message); } };
$('#wizard-exit').onclick = async () => { try { await flushDraft(); await loadWorkspace(); } catch (error) { toast(error.message); } };
$('#detail-back').onclick = () => { clearTimeout(state.scanTimer); state.scanTimer = null; loadWorkspace(); };
$('#delete-plan').onclick = () => { if (state.projectId) confirmDelete(state.projectId, state.plan?.brief?.product || state.plan?.name || 'this research'); };
$('#edit-plan').onclick = async () => {
  try { clearTimeout(state.scanTimer); state.scanTimer = null; const data = await api(`/api/plans/${state.projectId}`); restorePlanIntoWizard(data.plan);
    if ((data.scans || []).length) toast('Earlier scans keep the phrases and places they ran with. Run a new scan after editing to see results for the new setup.'); }
  catch (error) { toast(error.message); }
};
$('#detail-connect-apify').onclick = () => $('#apify-dialog').showModal();
$('#run-plan').onclick = () => { if (state.projectId) startScan($('#run-plan'), 'Run new scan <span>→</span>'); };
$('#connect-apify').onclick = () => $('#apify-dialog').showModal();
$('#apify-form').onsubmit = connectApify;
$('#apify-close').onclick = () => $('#apify-dialog').close();
$('#apify-cancel').onclick = () => $('#apify-dialog').close();
boot();
