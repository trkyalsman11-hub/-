// Reads documents inside the browser, free and without sending them anywhere:
// the PDF's own text where it is sound, optical recognition otherwise.
window.READER = (() => {
  const V = 'https://cdn.jsdelivr.net/npm/';
  const lat = s => s.replace(/[٠-٩]/g, c => c.charCodeAt(0) - 1632).replace(/[۰-۹]/g, c => c.charCodeAt(0) - 1776);
  const clean = s => lat(s.normalize('NFKC')).replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069\u0640\u064b-\u0652]/g, '').replace(/[ی]/g, 'ي').replace(/ک/g, 'ك').replace(/٫/g, '.').replace(/األ/g, 'الأ').replace(/اإل/g, 'الإ').replace(/لإل/g, 'للإ').replace(/[ \t\u00a0]+/g, ' ');
  // A text layer can be present and still be meaningless, so common words have to appear in it.
  const sound = t => { const n = (t.match(/[\u0600-\u06ff]/g) || []).length, w = (t.match(/(^|\s)(رقم|تاريخ|التاريخ|الرقم|شركة|حي|المملكة|قطعة|رخصة|صك|السجل|من|في)(?=\s|:|$)/g) || []).length; return n > 60 && w >= 4 && !/[\u0370-\u03ff\u02b0-\u02ff]{3}/.test(t); };
  async function layer(page) {
    const { items } = await page.getTextContent(), rows = [];
    for (const i of items) { if (!i.str.trim()) continue; const y = i.transform[5], h = Math.abs(i.transform[3]) || i.height || 8; let r = rows.find(r => Math.abs(r.y - y) < h * .5); if (!r) rows.push(r = { y, l: [] }); r.l.push({ x: i.transform[4], w: i.width || 0, h, t: i.str }); }
    rows.sort((a, b) => b.y - a.y).forEach(r => r.l.sort((a, b) => b.x - a.x));
    return { text: clean(rows.map(r => r.l.map(c => c.t).join('  ')).join('\n')), ...pairs(rows) };
  }
  // Forms print a label, a colon, then the value beside it; a value may go on in the line below.
  function pairs(rows) {
    const kv = []; let above = [], head = { h: 0, t: '' };
    for (const r of rows) {
      const C = [];
      for (const c of r.l) { const p = C[C.length - 1], t = clean(c.t).trim(); if (p && !/:$/.test(p.t) && p.x - (c.x + c.w) < c.h * 1.3) { p.t += ' ' + t; p.w += p.x - c.x; p.x = c.x; } else C.push({ x: c.x, w: c.w, h: c.h, t }); }
      const now = [];
      C.forEach((c, i) => {
        c.t = c.t.replace(/ +:/g, ':').trim();
        if (c.h > head.h + .5 && /[\u0600-\u06ff]{3}/.test(c.t) && c.t.length < 60 && !/:/.test(c.t)) head = c;
        const m = /^([^:]{2,45}):\s*(.*)$/.exec(c.t), n = C[i + 1];
        if (m && !/^\d|https?$/.test(m[1])) { const e = { k: m[1].trim(), v: m[2], x: c.x, w: c.w, y: r.y }; if (!e.v && n && !/:/.test(n.t.replace(/\d:\d/g, ''))) { e.v = n.t; e.x = n.x; e.w = n.w; n.used = 1; } if (e.v) { kv.push(e); now.push(e); } }
        else if (!c.used) { const u = above.find(e => e.y - r.y < c.h * 2.2 && c.x < e.x + e.w && c.x + c.w > e.x); if (u) { u.v += ' ' + c.t; u.y = r.y; now.push(u); } }
      });
      above = [...now, ...above.filter(e => !now.includes(e) && e.y - r.y < 24)];
    }
    return { kv: kv.map(e => [e.k, e.v.trim()]), head: head.t };
  }
  let worker;
  const ocr = async (img, say) => {
    if (!worker) {
      if (!window.Tesseract) await new Promise((ok, no) => { const s = document.createElement('script'); s.src = V + 'tesseract.js@5.1.1/dist/tesseract.min.js'; s.onload = ok; s.onerror = () => no({ code: 'ocr' }); document.head.append(s); });
      say('جارٍ تجهيز القارئ لأول مرة…');
      worker = Tesseract.createWorker(['ara', 'eng'], 1, { workerPath: V + 'tesseract.js@5.1.1/dist/worker.min.js', corePath: V + 'tesseract.js-core@5.1.1' });
      worker.catch(() => { worker = null; });
    }
    let w; try { w = await worker; } catch { throw { code: 'ocr' }; }
    return clean((await w.recognize(img)).data.text);
  };
  const colon = t => t.split('\n').map(l => /^([\u0600-\u06ff \/]{3,40}?) ?: ?(.{1,150})$/.exec(l.trim())).filter(Boolean).map(m => [m[1].trim(), m[2].trim()]);
  async function pages(f, lib, say) {
    if (!lib) { const t = await ocr(f, say); return [{ text: t, scan: true, kv: colon(t), head: '' }]; }
    const doc = await lib.getDocument({ data: await f.arrayBuffer(), isEvalSupported: false }).promise, out = [], n = Math.min(doc.numPages, 12);
    for (let i = 1; i <= n; i++) {
      const p = await doc.getPage(i); let { text: t, kv, head } = await layer(p), scan = false;
      if (!sound(t)) {
        say(`جارٍ قراءة الصفحة ${i} من ${n}…`);
        const v = p.getViewport({ scale: 1 }), vp = p.getViewport({ scale: 2400 / Math.max(v.width, v.height) }), c = document.createElement('canvas');
        c.width = vp.width; c.height = vp.height; await p.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise;
        t = await ocr(c, say); scan = true; c.width = 0; kv = colon(t); head = '';
      }
      out.push({ text: t, scan, kv, head });
    }
    return out;
  }
  // ---- fields, by document type. Anything not found stays empty; nothing is guessed.
  const DATE = '\\d{1,4}[-/]\\d{1,2}[-/]\\d{1,4}', N = '\\d[\\d,]*(?:\\.\\d+)?', SIDES = ['الشمالي', 'الجنوبي', 'الشرقي', 'الغربي'];
  const TYPES = [
    ['فاتورة رسوم', /فاتورة (تحصيل|رسوم|ضريبية|مبسطة|سداد)|[إا]يصال سداد|^فاتورة$/m, 'invoice'],
    ['صك تسجيل ملكية', /صك تسجيل ملكية|صحيفة عقارية|(^|\n)صك ملكية/, 'deed'],
    ['محضر دمج', /محضر (ال)?دمج|بعد الدمج/, 'merge'], ['محضر تجزئة', /محضر (ال)?تجزئة|بعد التجزئة/, 'merge'],
    ['رخصة بناء', /رخصة بناء/, 'permit'], ['رخصة هدم', /رخصة هدم/, 'permit'],
    ['تقرير مساحي', /(ال)?تقرير (ال)?مساح[يى]|قرار (ال)?مساح[يى]|دمج قطع الأراضي|اليا وصادر من المكتب الهندسي/, 'survey'],
    ['ترخيص بيع على الخارطة', /على الخارطة|وافي/], ['شهادة إشغال', /شهادة [اإ]شغال/], ['شهادة إتمام بناء', /شهادة [اإ]تمام/], ['شهادة سلامة', /الدفاع المدني|شهادة سلامة/],
    ['شهادة تسجيل الشركة', /تسجيل الشركة|Company Registration/i, 'company'],
    ['إشعار الرقم الموحد', /رقم \S+ الموحد هو|منشأتكم الموحد/, 'unified'],
    ['رمز التجاري QR', /رمزك التجاري/, 'qr'],
    ['شهادة السجل التجاري', /شهادة السجل التجار/, 'cr'],
    ['شهادة الزكاة', /شهادة.{0,20}(زكاة|الزكاة)/], ['عضوية الغرفة التجارية', /(عضوية|اشتراك).{0,20}الغرفة/], ['رخصة فال', /رخصة فال|الوساطة العقارية/], ['رخصة نشاط تجاري', /رخصة (نشاط|تجارية|بلدية)/], ['تصريح بلدي', /تصريح/],
  ];
  const lines = t => t.split('\n').map(l => l.trim()).filter(Boolean);
  const typeOf = t => { const top = t.replace(/أ(?=ليا وصادر)/g, 'ا').split('\n').filter(l => !/ : |: |\S:$/.test(l) || /الموحد هو|Registration/.test(l)).join('\n'); return TYPES.find(x => x[1].test(top)); };
  const cal = (d, s) => { if (!d) return {}; const y = Math.max(...d.split(/[-/]/).map(Number)); return y > 1300 && y < 1600 ? { [s + 'Hijri']: d } : y > 1900 && y < 2200 ? { [s + 'Gregorian']: d } : {}; };
  function doc(type, kind, text, scan, kv, head) {
    const L = lines(text), D = [], o = { type, details: D, unclear: [], permanent: null }, m = re => { for (const l of L) { const x = re.exec(l); if (x) return x; } return null; }, add = (label, value) => { value = String(value ?? '').trim(); if (value && !D.some(d => d.label === label)) D.push({ label, value }); };
    const place = (hay, plan, block, plot) => [hay && 'حي ' + hay.replace(/^حي /, ''), plan && 'مخطط ' + plan, block && 'بلوك ' + block, plot && 'قطعة ' + plot].filter(Boolean).join(' - ');
    let x;
    if (kind === 'survey') {
      const no = m(/^(\d+) ?\/ ?(1[34]\d\d)(?= |$)/), dt = m(new RegExp('^(' + DATE + ') (قطاع .+|بلدية .+)$')), pl = m(/^(\d{2,6}) (حي .+)$/), pt = m(new RegExp('^(\\S+) (السجل العقاري|سجل عقاري|صك\\S*(?: \\S+)?) (\\d{8,}) (' + DATE + ')$')), ow = m(/^(.*[\u0600-\u06ff].*?) (\d{10}) (السجل التجاري|سجل تجاري|الهوية.*|هوية.*)$/), am = m(/(?:^|\s)([اأ]مانة .+)$/);
      if (no) o.number = no[1] + ' / ' + no[2];
      const b = !no && m(/^(\d{12}) [اأ]مانة /), many = L.map(l => new RegExp('^(\\S+) (السجل العقاري|سجل عقاري) (\\d{16}) (' + DATE + ')$').exec(l)).filter(Boolean), plots = [...new Set(many.map(r => r[1]))]; if (b) o.number = b[1];
      Object.assign(o, cal(dt?.[1], 'issue')); o.issuer = am?.[1]; o.holder = ow?.[1];
      const p2 = !pl && m(/^(\d{2,6}) .*\( ([\u0600-\u06ff ]+)$/), plan = pl?.[1] || p2?.[1], plot = plots.length > 1 ? plots.join(' و') : pt?.[1]; o.project = place(pl?.[2] || p2?.[2], plan, '', plot); o.title = 'قرار مساحي' + (o.project ? ' - ' + o.project : '');
      add('الجهة', dt?.[2]); add('الحي', pl?.[2] || p2?.[2]); add('رقم المخطط', plan); if (plots.length > 1) many.slice(0, plots.length).forEach(r => add(`صك القطعة ${r[1]}`, `${r[3]}، بتاريخ ${r[4]}`)); add('رقم القطعة', plot); add('نوع هوية المالك', ow?.[3]); add('رقم هوية المالك', ow?.[2]); if (plots.length < 2) { add('نوع وثيقة الملكية', pt?.[2]); add('رقم وثيقة الملكية', pt?.[3]); add('تاريخ وثيقة الملكية', pt?.[4]); }
      if (x = m(new RegExp('^(' + N + ') (' + N + ')(?: م ?2|$)'))) { add('المساحة الإجمالية حسب وثيقة الملكية', x[1]); add('المساحة الإجمالية حسب الطبيعة', x[2]); }
      const S = L.map(l => new RegExp('^((?:قطع|القطعة|شارع|ممر|مر |ارض|أرض|حديقة|مواقف|جار).*?) (' + N + ') (' + N + ')$').exec(l)).filter(Boolean);
      if (S.length === 4) S.forEach((s, i) => { if (/\+/.test(s[1])) { add(`الحد ${SIDES[i]} حسب الطبيعة`, `${s[1].split(/ \+ /)[0].replace(/ \+$/, '')}، الطول ${s[3]}`); if (!o.unclear.length) o.unclear.push('بعض الحدود متعددة الأضلاع ونصها مختصر، فراجعها من الأصل.'); return; } let t = s[1], a = t, b = t; const h = (t.length - 1) / 2; if (t.slice(0, h) === t.slice(h + 1)) a = b = t.slice(0, h); else { const k = t.slice(1).search(/ (قطع|القطعة|شارع|ممر)/); if (k > 0) { a = t.slice(0, k + 1); b = t.slice(k + 2); } } add(`الحد ${SIDES[i]} حسب وثيقة الملكية`, `${a}، الطول ${s[2]}`); add(`الحد ${SIDES[i]} حسب الطبيعة`, `${b}، الطول ${s[3]}`); });
      else o.unclear.push('تعذرت قراءة الحدود والأطوال كاملة.');
      if (x = m(/^(\d{6}\.\d+) (\d{7}\.\d+)$/)) { add('الإحداثيات - الشرقيات', x[1]); add('الإحداثيات - الشماليات', x[2]); }
      const Q = L.map(l => /^\d{6,} (\d{2}\.\d{4,}) E (\d{2}\.\d{4,}) N$/.exec(l)).filter(Boolean); if (Q.length) add(`الإحداثيات (${Q.length} نقاط)`, Q.map((q, i) => `${i + 1}) ${q[2]}، ${q[1]}`).join('؛ '));
      add('الرقم المساحي في بلدي', m(/الرقم المساحي في بلدي (\d+)/)?.[1]); add('مرحلة النطاق العمراني', m(/^مرحلة (\d+)/)?.[1]);
      add('المكتب الهندسي', m(/^(.+?) (?:مستوي|منحدر|غير مستوي|أرض فضاء)$/)?.[1]);
      if (x = m(new RegExp('^(' + N + ') (\\d{8,12}) (' + DATE + ')$'))) { add('الرسوم المستحقة على التقرير المساحي', x[1]); add('رقم فاتورة السداد', x[2]); add('تاريخ السداد', x[3]); }
    } else if (kind === 'permit') {
      const no = m(/^(\d{3,12}) ([اإ]صدار|تعديل.*|تجديد.*|[اإ]ضافة.*|نقل.*)$/), hd = m(/رخصة (?:بناء|هدم) (.+?) (?:منطقة|[اأ]مانة) (.+)$/), id = m(/^(سارية|منتهية|ملغاة|موقوفة) (\d{10}) (.+)$/), i = L.findIndex(l => id && l === id[0]), ds = L.slice(i + 1, i + 5).map(l => new RegExp('^(' + DATE + ')(?: (.*))?$').exec(l)).filter(Boolean), pi = L.findIndex(l => new RegExp('(?:سجل عقاري|السجل العقاري|صك\\S*) \\d{8,} ' + DATE + '$').test(l)), pt = pi > 0 && /^(.+?) (\S+) (سجل عقاري|السجل العقاري|صك\S*) (\d{8,}) (\S+)$/.exec(L[pi]);
      o.permanent = false; o.number = no?.[1]; o.holder = hd?.[1]?.replace(/ شركة$/, ''); o.issuer = hd && 'أمانة منطقة ' + hd[2];
      Object.assign(o, cal(ds[0]?.[1], 'issue'), cal(ds[1]?.[1], 'expiry')); const hay = /حي .+$/.exec(ds[0]?.[2] || '')?.[0], plot = pt?.[1], plan = pt?.[2];
      o.project = place(hay, plan, '', plot); o.title = [type, no?.[1], o.project].filter(Boolean).join(' - ');
      add('نوع الطلب', no?.[2]); add('حالة الرخصة', id?.[1]); add('رقم هوية المالك', id?.[2]); add('الجهة', id?.[3]); add('الحي', hay); add('عدد المباني', ds[1]?.[2]);
      if (pi > 2) { add('التصنيف الرئيسي', L[pi - 2]); add('التصنيف الفرعي', L[pi - 1]); }
      if (pt) { add('رقم المخطط', plan); add('رقم القطعة', plot); add('نوع وثيقة الملكية', pt[3]); add('رقم وثيقة الملكية', pt[4]); add('تاريخ وثيقة الملكية', pt[5]); if (/[.،]|-/.test(plot)) o.unclear.push('رقم القطعة مركب أو مختصر في الرخصة، فتحقق منه.');
        const S = L.slice(pi + 1, pi + 5).map(l => new RegExp('^(.+?) (' + N + ') (' + N + ')$').exec(l)); if (S.every(Boolean) && S.length === 4) S.forEach((s, k) => add('الحد ' + SIDES[k], `${s[1].replace(/^مر /, 'ممر ')}، الطول ${s[2]}، الارتداد ${s[3]}`)); else o.unclear.push('تعذرت قراءة الحدود والأطوال كاملة.');
        const R = L.slice(pi + 5), a = R.findIndex(l => new RegExp('^' + N + '$').test(l)); if (a === 0) add('مساحة الأرض', R[0]);
        R.forEach((l, k) => { const c = new RegExp('^([^\\d-][^\\d]*?) (\\d+) ([^\\d]+?) (\\d+) (' + N + ')$').exec(l); if (c) add('مكونات البناء - ' + c[1] + (D.some(d => d.label === 'مكونات البناء - ' + c[1]) ? ' ' + (k + 1) : ''), `${c[2]} وحدة، ${c[3]}، عدد الأدوار ${c[4]}، المساحة ${c[5]}`); });
        const T = R.map(l => new RegExp('^(' + N + ') (\\d+\\.\\d+)$').exec(l)).find(Boolean); if (T) { add('مساحة البناء الكلية', T[1]); add('نسبة البناء', T[2]); }
        const sv = R.map(l => new RegExp('^(\\d{10,12}) (' + DATE + ')$').exec(l)).find(Boolean); if (sv) { add('رقم القرار المساحي', sv[1]); add('تاريخ القرار المساحي', sv[2]); }
        const rc = R.map(l => new RegExp('^(\\d{8,12}) (' + DATE + ') (\\d+\\.\\d+)$').exec(l)).find(Boolean), alone = R.map(l => /^\d+(\.\d+)?$/.test(l) ? l : '').filter(Boolean);
        if (rc) { add('رقم إيصال السداد', rc[1]); add('تاريخ السداد', rc[2]); const lat0 = alone.find(v => (+v > 15 && +v < 34 && /\.\d{4}/.test(v)) || (+v > 1e6 && +v < 4e6)); if (lat0) { add('إحداثيات الموقع - الشماليات', lat0); add('إحداثيات الموقع - الشرقيات', rc[3]); } const fee = alone.filter(v => v !== lat0 && v !== R[0]).pop(); if (fee) add('الرسوم المستحقة على الرخصة', fee); }
      }
      x = m(/رقم الرخصة في بلدي (\d+)/); add('رقم الرخصة في بلدي', x?.[1]);
      let n = 0, open = false; for (const l of L) { if (/^- /.test(l)) { open = !/رقم الرخصة في بلدي|حجم المخلفات/.test(l); if (open) D.push({ label: 'اشتراط ' + ++n, value: l.slice(2) }); else if (/حجم المخلفات/.test(l)) add('حجم المخلفات', /[\d.]+/.exec(l)?.[0]); } else if (open && /[\u0600-\u06ff]/.test(l) && !/www|^\d/.test(l) && l.length > 15) D[D.length - 1].value += ' ' + l; }
    } else if (kind === 'deed') {
      o.permanent = true; o.issuer = /سجل العقاري|رقم العقار/.test(text) ? 'الهيئة العامة للعقار - السجل العقاري' : ''; o.number = m(/رقم العقار ?\/? ?(\d{10,})/)?.[1];
      x = m(new RegExp('^(\\S+) (.+?) (\\d+) (\\S+) (\\S+) (' + N + ') ([^\\d]+)$')); const pub = m(new RegExp('تاريخ الن(?:شر|رش):? ?(' + DATE + ')')); Object.assign(o, cal(pub?.[1], 'issue'));
      const ow = m(/^(.+?) 100(?:\.0+)? ?% (.+?) (\d{10})$/) || m(/^(.+?) \d+(?:\.\d+)? ?% (.+?) (\d{10})$/); o.holder = ow?.[1];
      if (x) { ['المدينة', 'الحي', 'المخطط', 'البلك', 'القطعة', 'المساحة', 'الاستعمالات'].forEach((l, i) => add(l, x[i + 1])); o.project = place(x[2], x[3], x[4], x[5]); }
      add('نسبة التملك', /(\d+(?:\.\d+)?) ?%/.exec(ow?.[0] || '')?.[0]); add('رقم هوية المالك', ow?.[3]); add('رقم صك التملك السابق', m(new RegExp('^\\d+ ' + DATE + ' (\\d{10,})$'))?.[1]);
      o.title = type + (o.project ? ' - ' + o.project : '');
    } else if (kind === 'merge') {
      o.permanent = true; const R = L.map(l => new RegExp('^(\\d{16}) (' + DATE + ') (\\d+) (\\d+) (\\d+) (' + N + ')$').exec(l)).filter(Boolean), plan = R[0]?.[3], block = R[0]?.[5];
      o.issuer = /balad|بلدي/.test(text) ? 'أمانة منطقة الرياض - بلدي' : ''; o.issuer = /منطقة الرياض/.test(text) ? o.issuer : (o.issuer && 'بلدي'); o.number = m(/(?:^|\s)(4\d{11})(?=\s|$)/)?.[1]; add('عدد القطع قبل الدمج', m(/عدد القطع قبل الدمج (\d+)/)?.[1]);
      add('رقم المخطط', plan); add('رقم البلوك', block); add('رقم القطعة', R.map(r => r[4]).join(' و')); R.forEach(r => add(`القطعة ${r[4]} قبل الدمج`, `المساحة ${r[6]} م²، صك/سجل عقاري ${r[1]}، بتاريخ ${r[2]}`));
      const e = L.findIndex(l => /بعد (الدمج|التجزئة) وفق|لتصبح الحدود/.test(l)), A = L.slice(e < 0 ? 0 : e); add('المساحة الإجمالية بعد الدمج', A.map(l => new RegExp('المساحة الإجمالية (' + N + ')').exec(l)).find(Boolean)?.[1]);
      ['الشمال', 'الجنوب', 'الشرق', 'الغرب'].forEach(k => { const b = A.slice(0, 9).find(l => l.startsWith(k + ' ')); const t = b && /^\S+ (.+?(?:قطعة رقم \d+(?: وقطعة رقم \d+)?|\d+(?:\.\d+)? متر(?: وقطعة رقم \d+)?))(?= |$)/.exec(b); add(`حد ${k} بعد الدمج`, t?.[1]); });
      const P = []; let on = false; for (const l of A) { if (/الشماليات/.test(l)) { if (P.length) break; on = true; continue; } const c = on && /^(\d+) (\d{2}\.\d{5,}) (\d{2}\.\d{5,})/.exec(l); if (c) P.push(c); else if (P.length) break; } if (P.length > 2) add(`إحداثيات القطعة بعد الدمج (${P.length} نقاط)`, P.map(c => `${c[1]}) ${c[2]}، ${c[3]}`).join('؛ '));
      x = m(/^(\d{10}) (.+?) 100/); o.holder = x?.[2]; add('رقم هوية المالك', x?.[1]); if (R.length) { o.project = place('', plan, block, R.map(r => r[4]).join(' و')); } o.title = type + (plan ? ` - مخطط ${plan} - بلوك ${block}` : ''); if (!o.number) o.unclear.push('تعذرت قراءة رقم المحضر وتاريخه من أعلى الصفحة.');
    } else if (kind === 'cr' || kind === 'company' || kind === 'unified' || kind === 'qr') {
      o.issuer = 'وزارة التجارة'; o.permanent = kind === 'unified' || kind === 'qr' ? true : null; const firm = /(شركة|مؤسسة) [\u0600-\u06ff ]{4,}/.exec(L.filter(l => !/صفات|نوع|الاسم|مدة|تسجيل|بيانات|حالة/.test(l)).find(l => /^(شركة|مؤسسة) /.test(l)) || L.find(l => /الاسم التجاري.*(شركة|مؤسسة) /.test(l))?.replace(/^.*?(?=شركة|مؤسسة)/, '') || ''); o.holder = firm?.[0].trim();
      o.number = m(/(?:الرقم الوطني الموحد|الرقم الموحد|السجل التجاري|رقم السجل) ?:? ?(\d{10})(?!\d)/)?.[1]; Object.assign(o, cal(m(new RegExp('تاريخ الإصدار ?:? ?(' + DATE + ')'))?.[1], 'issue'));
      for (const k of ['نوع الكيان', 'حالة السجل']) add(k, m(new RegExp(k + ' ?:? ?([\\u0600-\\u06ff ]+)'))?.[1]?.trim().split(' ').slice(0, k[0] === 'ح' ? 1 : 3).join(' ')); o.title = [type, o.holder].filter(Boolean).join(' - ');
    }
    const get = re => kv.find(([k, v]) => re.test(k) && v)?.[1], day = v => new RegExp(DATE).exec(v || '')?.[0];
    if (kind === 'invoice') {
      const svc = get(/^(نوع )?الخدمة$|^تصنيفها$|^الوصف$/), G = kv.filter(([k]) => /تاريخ (الفاتورة|الإصدار|الاصدار)/.test(k)).map(x => day(x[1])).filter(Boolean), due = day(get(/السداد قبل|تاريخ الاستحقاق|آخر موعد|اخر موعد/));
      o.permanent = null; o.number = /\d{4,}/.exec(get(/^رقم (الفاتورة|السداد|الإيصال|الايصال)/) || '')?.[0]; G.forEach(g => Object.assign(o, cal(g, 'issue'))); Object.assign(o, cal(due, 'expiry'));
      o.holder = get(/^(الاسم|اسم العميل|العميل)$/); o.title = ['فاتورة رسوم', svc, o.number].filter(Boolean).join(' - '); add('الخدمة', svc); add('آخر موعد للسداد', due);
      for (const l of L) if (x = /^(\d{1,4}) ([\u0600-\u06ff][\u0600-\u06ff ]{3,}?) (\d[\d,]*\.\d\d)$/.exec(l)) add(x[2], x[3] + ' ريال'); else if (x = /^(?:الإجمالي|الاجمالي|المجموع).*? (\d[\d,]*\.\d\d)$/.exec(l)) add('إجمالي المبلغ', x[1] + ' ريال');
      if (/قرار|رخصة|رخصه|صك|محضر/.test(svc || '')) o.unclear.push('هذه فاتورة رسوم، وليست الوثيقة نفسها. أرفق الوثيقة عند صدورها.');
    }
    // whatever a known layout did not give is taken from the labels printed on the page
    if (!o.type && head) o.type = head;
    if (!o.number) o.number = /[\w/-]*\d[\w/-]*(?: \/ \d+)?/.exec(get(/^رقم (الرخصة|الترخيص|الشهادة|التصريح|الوثيقة|العقد|الطلب|القرار|المعاملة|السجل|الصك|البوليصة|الخطاب|المحضر)/) || get(/^(الرقم|License No|Certificate No|رقم)$/i) || '')?.[0];
    if (!o.issueHijri && !o.issueGregorian) for (const [k, v] of kv) if (/(الإصدار|الاصدار|إصدارها|اصدارها|^التاريخ|تاريخ القرار|تاريخ الطلب|بداية|Issue)/i.test(k)) Object.assign(o, cal(day(v), 'issue'));
    if (!o.expiryHijri && !o.expiryGregorian) for (const [k, v] of kv) if (/(انتهاء|الانتهاء|إنتهائها|نهاية|صالح|سارية حتى|Expir)/i.test(k)) Object.assign(o, cal(day(v), 'expiry'));
    o.holder ||= get(/^(الاسم|الاسم التجاري|اسم (المالك|المنشأة|المنشاة|العميل|صاحب.*|المستفيد|الشركة|المرخص له)|المالك|صاحب الرخصة)$/); o.issuer ||= get(/^(الجهة المصدرة|جهة الإصدار|جهة الاصدار|مصدرها|الأمانة|البلدية)$/);
    const org = L.map(l => /^(?:المملكة العربية السعودية )?((?:وزارة|أمانة|امانة|بلدية|الهيئة|هيئة|المركز|الغرفة) [\u0600-\u06ff ]{4,40})/.exec(l)?.[1]).filter(Boolean); if (kind === 'invoice' || !o.issuer) o.issuer = org.find(l => /مانة/.test(l))?.trim() || org[0]?.trim() || o.issuer;
    if (!o.project) { const hay = get(/^(الحي|اسم الحي)$/), plan = get(/^(رقم )?المخطط$/), plot = get(/^(رقم )?القطعة$|^رقم قطعة الأرض$/); o.project = place(hay, plan, get(/^(رقم )?(البلوك|البلك)$/), plot); }
    if (!kind || kind === 'invoice' || D.length < 6) for (const [k, v] of kv) if (v !== '.00' && !/^رقم الفاتورة|الدعم الفني|^بيانات/.test(k + (kind === 'invoice' && /^(تاريخ|الاسم$|نوع الخدمة|تصنيفها)/.test(k) ? ' الدعم الفني' : '')) && D.length < 60) add(k, v.slice(0, 300));
    if (!kind && !scan && D.length < 3) o.unclear.push('هذا النموذج غير معروف للقارئ، وقُرئ منه القليل. أكمل البيانات من الأصل.');
    o.title ||= [o.type, o.number, o.project].filter(Boolean).join(' - ');
    if (scan) o.unclear.unshift('قُرئت من صورة، فطابق الأرقام والتواريخ مع الأصل.');
    if (!o.number) o.unclear.push('لم يُعرف رقم الوثيقة. أدخله من الأصل.');
    return o;
  }
  async function documents(f, lib, say) {
    const P = await pages(f, lib, say), G = []; const id = t => /رقم العقار ?\/? ?(\d{10,})/.exec(t)?.[1];
    P.forEach((p, i) => {
      const t = typeOf(p.text), last = G[G.length - 1];
      if (last && (!t || (t[0] === last.t?.[0] && !(id(p.text) && last.id && id(p.text) !== last.id)))) { last.text += '\n' + p.text; last.kv.push(...p.kv); last.scan ||= p.scan && !!t; last.id ||= id(p.text); return; }
      if (last && !last.t) { Object.assign(last, { t, kv: [...last.kv, ...p.kv], text: last.text + '\n' + p.text, scan: last.scan || p.scan, id: id(p.text) }); return; }
      G.push({ page: i + 1, t, kv: [...p.kv], head: p.head, text: p.text, scan: p.scan, id: id(p.text) });
    });
    return G.map(g => ({ ...doc(g.t?.[0] || '', g.t?.[2], g.text, g.scan, g.kv, g.head), page: g.page }));
  }
  return { pages, documents, pairs, doc, typeOf, clean };
})();
