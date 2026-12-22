/* Mission engine: a step-by-step entry form built entirely from /api/entities/<name>/.
   Nothing here knows about specific OCSF entities. */
(function () {
  'use strict';
  const api = (...a) => window.neonApi(...a);

  const GROUP_STEPS = [
    ['classification', 'Classify', 'What kind of activity this is and how serious it is.'],
    ['occurrence', 'Timing', 'When it happened.'],
    ['primary', 'Main details', 'Who and what was involved.'],
    ['context', 'Context', 'Extra background that helps an analyst.'],
    ['', 'Other', 'Remaining attributes.'],
  ];
  const LONG_TEXT = /(^|_)(message|description|raw_data|command_line|desc|body|summary|text)$/;

  const isEmpty = (v) => v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0) ||
    (typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length === 0);

  function pad(n) { return String(n).padStart(2, '0'); }
  function msToLocal(ms) {
    if (ms === null || ms === undefined || ms === '') return '';
    const d = new Date(Number(ms));
    if (isNaN(d)) return '';
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  document.addEventListener('alpine:init', () => {
    // Stack of sub-missions opened from link fields ("+ New Device").
    Alpine.store('subs', {
      stack: [], seq: 0,
      open(entity, caption, parentToken, field) {
        const token = 'sub' + (++this.seq);
        this.stack.push({ token, entity, caption, parentToken, field });
        return token;
      },
      close(token) { this.stack = this.stack.filter(s => s.token !== token); },
    });

    Alpine.data('mission', (cfg) => ({
      cfg, token: cfg.token || 'main', embedded: !!cfg.embedded,
      loading: true, loadError: '', meta: null, fields: [], byName: {},
      values: {}, display: {}, options: {}, optionsLoading: {},
      step: 0, more: {}, touched: {}, showAll: false,
      issues: [], serverIntegrity: null, attempts: 0, saving: false, imported: false, checking: false,
      importOpen: false, importText: '', importError: '', validateTimer: null, lastSent: '',

      async init() {
        const r = await api(`/api/entities/${cfg.entity}/`);
        if (!r.ok) { this.loadError = r.data.error || 'Could not load the entity description.'; this.loading = false; return; }
        this.meta = r.data;
        this.fields = r.data.fields;
        this.fields.forEach(f => { this.byName[f.ocsf] = f; });
        if (cfg.pk) {
          const rec = await api(`/api/entities/${cfg.entity}/records/${cfg.pk}/`);
          if (!rec.ok) { this.loadError = rec.data.error || 'Could not load this entry.'; this.loading = false; return; }
          for (const [k, v] of Object.entries(rec.data.values)) if (!isEmpty(v)) this.values[k] = v;
          await this.preloadLinkLabels();
        }
        this.loading = false;
        this.$watch('values', () => this.scheduleValidate(), { deep: true });
        this.$watch('step', () => { this.loadStepOptions(); this.focusStep(); });
        this.loadStepOptions();
        this.validateNow();
        // Listen for sub-missions finishing that belong to this form.
        window.addEventListener('sub-saved', (e) => {
          const d = e.detail;
          if (d.parentToken !== this.token) return;
          const f = this.byName[d.field];
          (this.options[f.target] = this.options[f.target] || []).unshift({ id: d.id, label: d.label });
          if (f.kind === 'object') this.values[f.ocsf] = d.id;
          else this.values[f.ocsf] = [...(this.values[f.ocsf] || []), d.id];
          this.touched[f.ocsf] = true;
        });
      },

      // ---- steps -----------------------------------------------------------
      get siblingOf() {
        const m = {};
        this.fields.forEach(f => { if (f.sibling && this.byName[f.sibling]) m[f.sibling] = f; });
        return m;
      },
      get constraintFields() {
        const c = (this.meta && this.meta.constraints) || {};
        return [...(c.at_least_one || []), ...(c.just_one || [])];
      },
      isAuto(f) {
        if (f.derived && !this.siblingOf[f.ocsf]) return true;
        const parent = this.siblingOf[f.ocsf];
        if (parent) return String(this.values[parent.ocsf]) !== '99';
        return false;
      },
      usable(f) { return !f.deprecated || !isEmpty(this.values[f.ocsf]); },
      isMain(f) {
        return f.requirement !== 'optional' || this.constraintFields.includes(f.ocsf) || !isEmpty(this.values[f.ocsf]);
      },
      rank(f) {
        const kindRank = { primitive: 0, enum: 1, primitive_array: 2, enum_array: 2, object: 3, object_array: 4, json: 5 }[f.kind] ?? 6;
        const reqRank = { required: 0, recommended: 1, optional: 2 }[f.requirement] ?? 3;
        return [this.constraintFields.includes(f.ocsf) ? 0 : 1, reqRank, this.isAuto(f) ? 1 : 0, kindRank, f.ocsf];
      },
      sortFields(list) {
        return [...list].sort((a, b) => { const x = this.rank(a), y = this.rank(b);
          for (let i = 0; i < x.length; i++) { if (x[i] < y[i]) return -1; if (x[i] > y[i]) return 1; } return 0; });
      },
      get steps() {
        if (!this.meta) return [];
        const fields = this.sortFields(this.fields.filter(f => this.usable(f)));
        const out = [];
        if (this.meta.kind === 'event') {
          for (const [g, title, hint] of GROUP_STEPS) {
            const fs = fields.filter(f => (f.group || '') === g && !f.deprecated);
            if (fs.length) out.push({ key: g || 'other', title, hint, fields: fs });
          }
        } else {
          let main = fields.filter(f => this.isMain(f) && !f.deprecated);
          let rest = fields.filter(f => !this.isMain(f) && !f.deprecated);
          if (!main.length) { main = rest.slice(0, 6); rest = rest.slice(6); }
          out.push({ key: 'essentials', title: 'Essentials', hint: 'The fields that identify this Component.', fields: main });
          if (rest.length) out.push({ key: 'details', title: 'More details', hint: 'Optional extras. Fill only what you know.', fields: rest, allOptional: true });
        }
        const legacy = fields.filter(f => f.deprecated);
        if (legacy.length) out.push({ key: 'legacy', title: 'Legacy fields', hint: 'Removed from the schema but kept so no data is lost.', fields: legacy });
        out.push({ key: 'review', title: 'Review & save', hint: 'Check for damage, then save.', fields: [], review: true });
        return out;
      },
      get current() { return this.steps[this.step] || { fields: [] }; },
      visibleFields(s) {
        s = s || this.current;
        if (s.allOptional || s.key === 'legacy') return s.fields;
        return s.fields.filter(f => this.isMain(f) || this.more[s.key]);
      },
      hiddenCount(s) {
        s = s || this.current;
        if (s.allOptional || s.key === 'legacy') return 0;
        return s.fields.filter(f => !this.isMain(f)).length;
      },
      /** Index of the step where an issue can be fixed. Issues with no field of their own
          (a top-level "fill at least one of" rule) live on the step holding those fields;
          anything else without a home is shown on Review, so every error appears somewhere. */
      issueStep(issue) {
        const steps = this.steps;
        const top = this.topField(issue);
        let idx = steps.findIndex(s => !s.review && s.fields.some(f => f.ocsf === top));
        if (idx < 0 && top === '__all__') idx = steps.findIndex(s => !s.review && s.fields.some(f => this.constraintFields.includes(f.ocsf)));
        return idx < 0 ? steps.length - 1 : idx;
      },
      stepIndex(s) { return this.steps.findIndex(x => x.key === s.key); },
      stepErrors(s) {
        const i = this.stepIndex(s);
        return this.issues.filter(is => is.level === 'error' && this.issueStep(is) === i).length;
      },
      get orphanErrors() {
        const last = this.steps.length - 1;
        return this.issues.filter(is => is.level === 'error' && this.issueStep(is) === last);
      },
      stepDone(s) {
        if (s.review) return false;
        const i = this.stepIndex(s);
        const visited = i < this.step || s.fields.some(f => this.touched[f.ocsf]);
        const req = s.fields.filter(f => f.requirement === 'required' && !this.isAuto(f));
        const names = s.fields.map(f => f.ocsf);
        const c = (this.meta && this.meta.constraints) || {};
        const groupsOk = [c.at_least_one, c.just_one].every(g => !g || !g.some(n => names.includes(n)) || g.some(n => !isEmpty(this.values[n])));
        return visited && groupsOk && req.every(f => !isEmpty(this.values[f.ocsf])) && !this.stepErrors(s);
      },
      go(i) {
        if (i < 0 || i >= this.steps.length || i === this.step) return;
        const dir = i > this.step ? 1 : -1;
        this.step = i; window.neonSound('click');
        this.$nextTick(() => window.neonMotion && window.neonMotion.stepIn(this.$root.querySelector('[data-step-panel]'), dir));
      },
      next() { this.current.fields.forEach(f => { this.touched[f.ocsf] = true; }); this.go(this.step + 1); },
      prev() { this.go(this.step - 1); },
      focusStep() {
        this.$nextTick(() => {
          const el = this.$root.querySelector('[data-step-title]');
          if (el) el.focus({ preventScroll: this.embedded });
          if (!this.embedded) window.scrollTo({ top: 0, behavior: document.documentElement.classList.contains('fx-off') ? 'auto' : 'smooth' });
        });
      },

      // ---- integrity -------------------------------------------------------
      // Same rule as the server (ocsf/validation.py integrity()): every required field the
      // Logs page lists, plus one check per "fill at least one / exactly one" group.
      // Required fields that fill themselves in (class ids, type_uid) count as done, so
      // "total - done" is exactly the number of required problems you can fix.
      get integrity() {
        const req = this.fields.filter(f => f.requirement === 'required' && !f.deprecated);
        const auto = req.filter(f => this.isAuto(f)).length;
        let total = req.length, done = auto + req.filter(f => !this.isAuto(f) && !isEmpty(this.values[f.ocsf])).length;
        const c = (this.meta && this.meta.constraints) || {};
        for (const [kind, group] of [['at_least_one', c.at_least_one], ['just_one', c.just_one]]) {
          const g = (group || []).filter(n => this.byName[n] && !this.byName[n].deprecated);
          if (!g.length) continue;
          total += 1;
          const filled = g.filter(n => !isEmpty(this.values[n])).length;
          if (kind === 'at_least_one' ? filled > 0 : filled === 1) done += 1;
        }
        const pct = total ? Math.round(done * 100 / total) : 100;
        const tone = pct >= 100 ? (this.errorCount ? 'err' : 'ok') : pct >= 50 ? 'warn' : 'err';
        return { total, done, pct, tone, auto };
      },
      get segments() { const n = Math.max(this.integrity.total, 1); return Array.from({ length: Math.max(n, 6) }, (_, i) => i < Math.round(this.integrity.pct / 100 * Math.max(n, 6))); },
      get errorCount() { return this.issues.filter(i => i.level === 'error').length; },
      get warnCount() { return this.issues.filter(i => i.level === 'warning').length; },

      // ---- validation ------------------------------------------------------
      // Problems on auto-filled fields (type_uid, class ids...) resolve themselves once their source is set.
      relevant(issues) { return issues.filter(i => { const f = this.byName[this.topField(i)]; return !(f && this.isAuto(f)); }); },
      topField(issue) { return (issue.path || '').split(/[.[]/)[0] || issue.field; },
      fieldIssues(f) { return this.issues.filter(i => this.topField(i) === f.ocsf || (this.topField(i) === '__all__' && this.constraintFields.includes(f.ocsf))); },
      fieldState(f) {
        if (!(this.touched[f.ocsf] || this.showAll)) return '';
        const is = this.fieldIssues(f);
        if (is.some(i => i.level === 'error')) return 'err';
        if (is.some(i => i.level === 'warning' && i.code !== 'recommended') || (is.some(i => i.code === 'recommended') && this.showAll)) return 'warn';
        return '';
      },
      fieldOk(f) {
        if (this.isAuto(f) || !this.touched[f.ocsf] || isEmpty(this.values[f.ocsf])) return false;
        return !this.fieldIssues(f).some(i => i.level === 'error');
      },
      shownIssues(f) {
        if (!(this.touched[f.ocsf] || this.showAll)) return [];
        return this.fieldIssues(f).filter(i => i.level === 'error' || this.showAll || i.code !== 'recommended');
      },
      payload() {
        const out = {};
        for (const [k, v] of Object.entries(this.values)) {
          const f = this.byName[k];
          if (!f || isEmpty(v) || (this.isAuto(f) && f.derived)) continue;
          out[k] = v;
        }
        return out;
      },
      scheduleValidate() { clearTimeout(this.validateTimer); this.validateTimer = setTimeout(() => this.validateNow(), 350); },
      async validateNow() {
        const body = this.payload();
        const key = JSON.stringify(body);
        if (key === this.lastSent) return;
        this.lastSent = key;
        this.checking = true;
        const r = await api(`/api/entities/${cfg.entity}/validate/`, { method: 'POST', body: cfg.pk ? { ...body } : body });
        this.checking = false;
        if (r.ok || r.status === 200) {
          this.issues = this.relevant(r.data.issues || []);
          this.serverIntegrity = r.data.integrity;
          // Show derived values (class ids, activity names) in their locked fields.
          for (const [k, v] of Object.entries(r.data.derived || {})) {
            const f = this.byName[k];
            if (f && this.isAuto(f)) this.display['auto:' + k] = v;
          }
        }
      },

      // ---- field helpers ---------------------------------------------------
      widget(f) {
        if (this.isAuto(f)) return 'auto';
        if (f.kind === 'object') return 'link';
        if (f.kind === 'object_array') return 'links';
        if (f.kind === 'json') return 'json';
        if (f.kind === 'enum') return (f.choices.length <= 8 ? 'choices' : 'select');
        if (f.kind === 'enum_array') return 'multichoice';
        if (f.kind === 'primitive_array') return 'tags';
        if (f.base_type === 'boolean_t') return 'bool';
        if (f.type === 'timestamp_t') return 'time';
        if (['integer_t', 'long_t', 'float_t'].includes(f.base_type)) return 'number';
        if (LONG_TEXT.test(f.ocsf)) return 'textarea';
        return 'text';
      },
      autoText(f) {
        const v = this.display['auto:' + f.ocsf] ?? this.values[f.ocsf];
        if (isEmpty(v)) return 'Filled in automatically when you save';
        const c = (f.choices || []).find(c => String(c.value) === String(v));
        return c ? `${c.label} (${v})` : String(v);
      },
      set(f, v) { this.values[f.ocsf] = v; this.touched[f.ocsf] = true; },
      setText(f, v) { this.set(f, v === '' ? null : v); },
      setNum(f, raw) {
        if (raw === '' || raw === null) return this.set(f, null);
        const n = Number(raw);
        this.set(f, Number.isFinite(n) ? (f.base_type === 'float_t' ? n : Math.trunc(n)) : raw);
      },
      setTime(f, local) { this.set(f, local ? new Date(local).getTime() : null); },
      now(f) { this.set(f, Date.now()); },
      timeValue(f) { return msToLocal(this.values[f.ocsf]); },
      pick(f, value) {
        this.set(f, String(this.values[f.ocsf]) === String(value) ? null : value);
        window.neonSound('click');
      },
      pickSelect(f, raw) {
        if (raw === '') return this.set(f, null);
        const c = f.choices.find(c => String(c.value) === raw);
        this.set(f, c ? c.value : raw);
      },
      toggleMulti(f, value) {
        const cur = [...(this.values[f.ocsf] || [])];
        const i = cur.findIndex(v => String(v) === String(value));
        if (i >= 0) cur.splice(i, 1); else cur.push(value);
        this.set(f, cur);
      },
      inMulti(f, value) { return (this.values[f.ocsf] || []).some(v => String(v) === String(value)); },
      addTag(f, el) {
        const raw = el.value.trim();
        if (!raw) return;
        let v = raw;
        if (['integer_t', 'long_t', 'float_t', 'port_t'].includes(f.base_type) && raw !== '' && !isNaN(Number(raw))) v = Number(raw);
        this.set(f, [...(this.values[f.ocsf] || []), v]);
        el.value = '';
      },
      removeAt(f, i) { const cur = [...(this.values[f.ocsf] || [])]; cur.splice(i, 1); this.set(f, cur); },
      jsonText(f) { const v = this.values[f.ocsf]; return isEmpty(v) ? '' : (typeof v === 'string' ? v : JSON.stringify(v, null, 2)); },
      setJson(f, raw) {
        if (!raw.trim()) { delete this.display['jsonerr:' + f.ocsf]; return this.set(f, null); }
        try { this.set(f, JSON.parse(raw)); delete this.display['jsonerr:' + f.ocsf]; }
        catch (e) { this.display['jsonerr:' + f.ocsf] = 'Not valid JSON yet: ' + e.message; }
      },

      // ---- links -----------------------------------------------------------
      async loadOptions(target, force) {
        if (!target || (this.options[target] && !force) || this.optionsLoading[target]) return;
        this.optionsLoading[target] = true;
        const r = await api(`/api/entities/${target}/records/?limit=200`);
        this.options[target] = r.ok ? r.data.results : [];
        this.optionsLoading[target] = false;
      },
      loadStepOptions() {
        (this.current.fields || []).forEach(f => { if (f.target) this.loadOptions(f.target); });
      },
      async preloadLinkLabels() {
        for (const f of this.fields) {
          if (!f.target || isEmpty(this.values[f.ocsf])) continue;
          await this.loadOptions(f.target);
          const ids = f.kind === 'object' ? [this.values[f.ocsf]] : this.values[f.ocsf];
          for (const id of ids) {
            if (typeof id === 'object' || this.options[f.target].some(o => o.id === id)) continue;
            const r = await api(`/api/entities/${f.target}/records/${id}/`);
            if (r.ok) this.options[f.target].push({ id, label: r.data.label });
          }
        }
      },
      linkLabel(f, id) {
        if (id && typeof id === 'object') return 'New ' + f.target_caption + ' from import';
        const o = (this.options[f.target] || []).find(o => o.id === id);
        return o ? o.label : `#${id}`;
      },
      setLink(f, raw) { this.set(f, raw === '' ? null : Number(raw)); },
      addLink(f, raw) {
        if (raw === '') return;
        const id = Number(raw);
        if (!(this.values[f.ocsf] || []).includes(id)) this.set(f, [...(this.values[f.ocsf] || []), id]);
      },
      newLinked(f) { Alpine.store('subs').open(f.target, f.target_caption, this.token, f.ocsf); window.neonSound('click'); },

      // ---- import ----------------------------------------------------------
      applyImport() {
        let data;
        try { data = JSON.parse(this.importText); } catch (e) { this.importError = 'That is not valid JSON: ' + e.message; return; }
        if (!data || typeof data !== 'object' || Array.isArray(data)) { this.importError = 'Paste one JSON object, like a single OCSF event.'; return; }
        const unknown = [];
        for (const [k, v] of Object.entries(data)) {
          if (!this.byName[k]) { unknown.push(k); continue; }
          this.values[k] = v; this.touched[k] = true;
        }
        this.imported = true; this.importOpen = false; this.importError = ''; this.showAll = true;
        Alpine.store('toasts').push({ tone: unknown.length ? 'warn' : 'heal', title: 'JSON loaded into the mission',
          text: unknown.length ? `Ignored ${unknown.length} unknown key(s): ${unknown.slice(0, 5).join(', ')}` : 'Review the steps, then save.' });
        this.go(this.steps.length - 1);
      },

      // ---- save ------------------------------------------------------------
      async save() {
        if (this.saving) return;
        this.saving = true;
        const body = { ...this.payload(), _client: { attempt_errors: this.attempts, tutorial: !!cfg.tutorial, imported: this.imported } };
        const url = cfg.pk ? `/api/entities/${cfg.entity}/records/${cfg.pk}/` : `/api/entities/${cfg.entity}/records/`;
        const r = await api(url, { method: cfg.pk ? 'PUT' : 'POST', body });
        this.saving = false;
        if (!r.ok) {
          this.attempts += 1; this.showAll = true;
          this.issues = r.data.issues ? this.relevant(r.data.issues) : this.issues;
          const errs = this.issues.filter(i => i.level === 'error');
          window.neonFx('damage');
          Alpine.store('toasts').push({ tone: 'err', title: 'Save blocked: ' + (errs.length || 1) + ' problem' + (errs.length === 1 ? '' : 's'),
            text: errs.length ? errs[0].message + (errs.length > 1 ? ` (+${errs.length - 1} more)` : '') : (r.data.error || 'The server refused the save.') });
          api('/hud-api/track/', { method: 'POST', body: { kind: 'fail', entity: cfg.entity, errors: errs.length } });
          const bad = this.steps.findIndex(s => this.stepErrors(s));
          if (bad >= 0 && bad !== this.step) this.step = bad;
          setTimeout(() => {
            const el = this.$root.querySelector('.field-card.f-err');
            if (el) { el.scrollIntoView({ block: 'center', behavior: document.documentElement.classList.contains('fx-off') ? 'auto' : 'smooth' }); el.querySelector('input,select,textarea,button')?.focus({ preventScroll: true }); }
            window.neonMotion && window.neonMotion.shakeErrors(this.$root);
          }, 120);
          return;
        }
        if (this.embedded) window.neonFx('heal');
        const msg = { tone: 'heal', title: (cfg.pk ? 'Saved ' : 'Created ') + r.data.label,
          text: (() => { const n = (r.data.warnings || []).filter(w => !/[.[]/.test(w.path || '')).length;
            return n ? `${n} recommended field${n === 1 ? '' : 's'} still empty.` : 'No warnings. Clean save.'; })() };
        if (this.embedded) {
          Alpine.store('toasts').push(msg);
          window.dispatchEvent(new CustomEvent('sub-saved', { detail: { parentToken: cfg.parentToken, field: cfg.field, id: r.data.id, label: r.data.label } }));
          Alpine.store('subs').close(this.token);
          window.neonRefreshProgress && window.neonRefreshProgress();
          return;
        }
        sessionStorage.setItem('neon.toast', JSON.stringify(msg));
        this.saving = true;
        if (window.neonMotion) await window.neonMotion.transmit(r.data.label);
        window.location.href = cfg.detailUrl.replace('{id}', r.data.id);
      },
      cancel() {
        if (this.embedded) Alpine.store('subs').close(this.token);
        else window.location.href = cfg.pk ? cfg.detailUrl.replace('{id}', cfg.pk) : cfg.listUrl;
      },
    }));
  });

})();
