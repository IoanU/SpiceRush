// Calm slide motion for the SpiceRush deck (adapted from FlowStage's animate.js, without the cinematic parts):
// a plain fade between slides and fade-in entrances for named shapes (found by objectName = <p:cNvPr name>).
const fs = require('fs');
const JSZip = require('jszip');

let id;
const ctn = (extra, inner) => `<p:cTn id="${id++}" ${extra}>${inner}</p:cTn>`;
const tgt = sp => `<p:tgtEl><p:spTgt spid="${sp}"/></p:tgtEl>`;
const setVisible = sp => `<p:set><p:cBhvr>${ctn('dur="1" fill="hold"', '<p:stCondLst><p:cond delay="0"/></p:stCondLst>')}${tgt(sp)}<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>`;
const fadeIn = (sp, dur) => setVisible(sp) + `<p:animEffect transition="in" filter="fade"><p:cBhvr>${ctn(`dur="${dur}"`, '')}${tgt(sp)}</p:cBhvr></p:animEffect>`;

function timingXml(effects, shapes) {
  id = 1;
  const root = id++, seq = id++, grp = id++, inner = id++;
  const items = [], builds = [];
  for (const e of effects) {
    const s = shapes[e.name];
    if (!s) throw new Error(`animate: no shape named "${e.name}"`);
    items.push(`<p:par>${ctn(`presetID="10" presetClass="entr" presetSubtype="0" fill="hold"${s.kind === 'sp' ? ' grpId="0"' : ''} nodeType="withEffect"`, `<p:stCondLst><p:cond delay="${e.delay}"/></p:stCondLst><p:childTnLst>${fadeIn(s.id, e.dur)}</p:childTnLst>`)}</p:par>`);
    if (s.kind === 'sp' && !builds.includes(s.id)) builds.push(s.id);
  }
  const bld = builds.length ? `<p:bldLst>${builds.map(b => `<p:bldP spid="${b}" grpId="0" animBg="1"/>`).join('')}</p:bldLst>` : '';
  return `<p:timing><p:tnLst><p:par><p:cTn id="${root}" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="${seq}" dur="indefinite" nodeType="mainSeq"><p:childTnLst><p:par><p:cTn id="${grp}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="${seq}"/></p:cond></p:stCondLst><p:childTnLst><p:par><p:cTn id="${inner}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>${items.join('')}</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn><p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst><p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq></p:childTnLst></p:cTn></p:par></p:tnLst>${bld}</p:timing>`;
}

function shapesOf(xml) {
  const out = {};
  const re = /<p:(sp|pic|graphicFrame)>\s*<p:nv\w+Pr>\s*<p:cNvPr id="(\d+)" name="([^"]*)"/g;
  let m;
  while ((m = re.exec(xml))) out[m[3]] = { id: m[2], kind: m[1] };
  return out;
}

/** spec: { slideNumber: [{ name, delay, dur }] } — every slide gets a plain fade transition. */
async function animate(file, nSlides, spec) {
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  for (let num = 1; num <= nSlides; num++) {
    const p = `ppt/slides/slide${num}.xml`;
    let xml = await zip.file(p).async('string');
    xml = xml.replace(/<p:transition[\s\S]*?<\/p:transition>|<p:transition[^>]*\/>/g, '').replace(/<p:timing>[\s\S]*?<\/p:timing>/g, '');
    const fx = spec[num] || [];
    const add = '<p:transition spd="med"><p:fade/></p:transition>' + (fx.length ? timingXml(fx, shapesOf(xml)) : '');
    if (xml.includes('<p:extLst>') && xml.lastIndexOf('<p:extLst>') > xml.lastIndexOf('</p:cSld>')) {
      const k = xml.lastIndexOf('<p:extLst>');
      xml = xml.slice(0, k) + add + xml.slice(k);
    } else xml = xml.replace('</p:sld>', add + '</p:sld>');
    zip.file(p, xml);
  }
  const clean = new JSZip();
  for (const [name, entry] of Object.entries(zip.files)) if (!entry.dir) clean.file(name, await entry.async('uint8array'), { createFolders: false });
  fs.writeFileSync(file, await clean.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' }));
}

module.exports = { animate };
