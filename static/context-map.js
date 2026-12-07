import {isRule, badges, provenanceHtml} from './context-provenance.mjs';
import {nodesForTable, downloadPath} from './dataset-downloads.mjs';
const escape=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let graph,focus,filter='',active='all';
const label=n=>n.properties?.canonicalName||n.properties?.name||n.properties?.displayName||n.properties?.['aws:glue:columnName']||n.properties?.columnName||n.properties?.tableName||n.id.split(/[/:#]/).filter(Boolean).at(-1);
const description=n=>n.properties?.definition||n.properties?.description||n.properties?.comment||n.summary||'';
const text=n=>JSON.stringify(n).toLowerCase();
const matches=n=>{const t=text(n);return (!filter||t.includes(filter))&&(active==='all'||active==='rules'&&(isRule(n)||t.includes('analysis_rules'))||active==='definitions'&&(t.includes('metric_definitions')||t.includes('entry_metrics'))||active==='sources'&&/transfers|game_logs/.test(t))};
let dialog=document.createElement('dialog');dialog.id='context-map-dialog';dialog.innerHTML=`<div class="section-title"><div><div class="eyebrow">AWS CONTEXT</div><h2>Context behind this answer</h2></div><button id="context-close" class="quiet">Close</button></div><p id="context-intro" class="muted"></p><div id="context-calculations"></div><details open class="context-rule-routes"><summary>Rule selection for this answer</summary><div id="context-rule-routes"></div></details><details class="context-datasets"><summary>Datasets · identifiers and offline downloads</summary><div id="context-datasets"></div></details><div class="context-toolbar"><div class="context-tabs" role="group" aria-label="Filter context nodes"><button data-context-tab="all">All context</button><button data-context-tab="sources">Sources</button><button data-context-tab="definitions">Definitions</button><button data-context-tab="rules">Rules</button></div><input id="context-search" type="search" aria-label="Search retrieved context" placeholder="Find a definition or rule…"></div><div class="context-layout"><nav id="context-node-list" aria-label="Retrieved context nodes"></nav><div><div id="context-network" role="group" aria-label="AWS Context relationship map"></div><div id="context-node-detail"></div></div></div><details class="context-audit"><summary>Retrieval record</summary><div id="context-audit"></div></details>`;document.body.append(dialog);
dialog.querySelector('#context-close').onclick=()=>dialog.close();dialog.querySelector('#context-search').oninput=e=>{filter=e.target.value.toLowerCase();render()};dialog.querySelector('.context-tabs').onclick=e=>{const b=e.target.closest('[data-context-tab]');if(b){active=b.dataset.contextTab;render()}};dialog.addEventListener('click',e=>{const b=e.target.closest('[data-context-node]');if(b){focus=b.dataset.contextNode;render()}});dialog.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-context-node]')){e.preventDefault();focus=e.target.dataset.contextNode;render()}});
function render(){
 const visible=graph.nodes.filter(matches);if(!visible.some(n=>n.id===focus))focus=visible[0]?.id;
 dialog.querySelectorAll('[data-context-tab]').forEach(b=>b.classList.toggle('active',b.dataset.contextTab===active));
 dialog.querySelector('#context-node-list').innerHTML=visible.length?visible.map(n=>`<button data-context-node="${escape(n.id)}" class="${n.id===focus?'selected':''}" aria-pressed="${n.id===focus}"><strong>${escape(label(n))}</strong><small>${escape(description(n).slice(0,95))}</small>${badges(n)}</button>`).join(''):'<p class="muted">No retrieved nodes match this filter.</p>';
 const selected=graph.nodes.find(n=>n.id===focus);if(!selected){dialog.querySelector('#context-network').innerHTML='';dialog.querySelector('#context-node-detail').innerHTML='';return}
 const adjacent=graph.edges.filter(e=>e.from===focus||e.to===focus);const ids=[...new Set(adjacent.map(e=>e.from===focus?e.to:e.from))];const neighbors=ids.map(id=>graph.nodes.find(n=>n.id===id)).filter(Boolean).slice(0,10);const positions=new Map([[focus,[340,190]]]);neighbors.forEach((n,i)=>{const a=2*Math.PI*i/Math.max(1,neighbors.length)-Math.PI/2;positions.set(n.id,[340+235*Math.cos(a),190+140*Math.sin(a)])});
 const svg=`<svg viewBox="0 0 680 380" aria-label="${escape(label(selected))} and its retrieved neighbors"><defs><marker id="context-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#76baff"/></marker></defs>${adjacent.filter(e=>positions.has(e.from)&&positions.has(e.to)).map(e=>{const a=positions.get(e.from),b=positions.get(e.to);return `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]-(b[0]-a[0])/Math.hypot(b[0]-a[0],b[1]-a[1])*(e.to===focus?27:17)}" y2="${b[1]-(b[1]-a[1])/Math.hypot(b[0]-a[0],b[1]-a[1])*(e.to===focus?27:17)}" stroke="#76baff" stroke-opacity=".5" marker-end="url(#context-arrow)"><title>${escape(JSON.stringify(e.properties))}</title></line>`}).join('')}${[selected,...neighbors].map(n=>{const [x,y]=positions.get(n.id),l=String(label(n));return `<g role="button" tabindex="0" aria-label="Inspect ${escape(l)}" data-context-node="${escape(n.id)}" class="context-svg-node"><circle cx="${x}" cy="${y}" r="${n.id===focus?25:15}" fill="${n.id===focus?'#4CFF5E':'#152a40'}" stroke="#76baff"/><text x="${x}" y="${y+39}" text-anchor="middle" fill="#edf2f7" font-size="12">${escape(l.length>26?l.slice(0,24)+'…':l)}</text></g>`}).join('')}</svg>`;
 dialog.querySelector('#context-network').innerHTML=svg+`<p class="footnote"><span class="context-key"></span> AWS-returned relationships · Click a node to explore its neighbors.${ids.length>10?' Showing 10 of '+ids.length+' adjacent retrieved nodes.':''}${!neighbors.length?' No adjacent nodes were returned in this bounded retrieval.':''}</p>`;
 const props=Object.entries(selected.properties||{});dialog.querySelector('#context-node-detail').innerHTML=`<span class="tag">RETRIEVED FROM AWS CONTEXT</span><h3>${escape(label(selected))}</h3><p>${escape(description(selected))}</p>${provenanceHtml(selected,graph.nodes,label)}<dl>${props.map(([k,v])=>`<dt>${escape(k)}</dt><dd>${escape(typeof v==='object'?JSON.stringify(v):v)}</dd>`).join('')}</dl><details><summary>Node identifier and relationships</summary><code>${escape(selected.id)}</code><ul>${adjacent.map(e=>`<li>${escape(label(graph.nodes.find(n=>n.id===e.from)||{id:e.from}))} → ${escape(label(graph.nodes.find(n=>n.id===e.to)||{id:e.to}))}<br><small>${escape(JSON.stringify(e.properties))}</small></li>`).join('')}</ul></details>`;
}
export function openContextMap(message){
 loadDatasets(message.context_graph);
 graph=message.context_graph||{status:'unavailable',nodes:[],edges:[]};focus=graph.nodes[0]?.id;active='all';filter='';dialog.querySelector('#context-search').value='';
 dialog.querySelector('#context-intro').textContent=graph.status==='ready'?`${graph.nodes.length} nodes and ${graph.edges.length} relationships retrieved for this answer. Reviewed catalog metadata and relationships were published through AWS Context curation and supplied to the analyst. Retrieval does not prove that every node influenced its wording.`:(graph.note||'This answer predates AWS Context integration. Ask a new question to inspect its retrieved context.');
 dialog.querySelector('#context-calculations').innerHTML=(graph.calculations||[]).length?`<details open class="context-calculations"><summary>Calculations used · application tools</summary><div>${graph.calculations.map(c=>`<article><strong>${escape(c.player||c.tool)}</strong><small>${escape(c.tool)} · strictly before ${escape(c.date)}</small>${c.stats?`<p>${c.stats.games} games · ${c.stats.minutes} minutes · ${(c.stats.mpg==null?'—':Number(c.stats.mpg).toFixed(1))} MPG${c.ranking?' · rank #'+c.ranking.rank:''}</p>`:''}${c.before_rank?`<p>Rank #${c.before_rank} → #${c.ranking.rank} since ${escape(c.baseline)}</p>`:''}${c.matches?`<p>${c.matches.map(m=>escape(m.player)).join(' · ')}</p>`:''}<span class="footnote">Player resolution and arithmetic are application evidence, separate from AWS graph relationships.</span></article>`).join('')}</div></details>`:'';
 renderRuleRoutes();
 dialog.querySelector('#context-audit').innerHTML=`<p>${escape(graph.retrieved_at||'No retrieval timestamp')}</p><p>Search and one-hop traversal; this view contains the bounded context retrieved for this answer, not the entire catalog.</p>${(graph.requests||[]).map(r=>`<p><strong>${escape(r.operation)}</strong>${r.query?' · '+escape(r.query):''}${r.purpose?' · '+escape(r.purpose):''}${r.seed_id?'<br>Seed: '+escape(r.seed_id):''}${r.has_more?'<br>More results available; retrieval limit reached.':''}<br><small>AWS request ID (not a dataset ID)</small><br><code>${escape(r.request_id)}</code></p>`).join('')}`;render();dialog.showModal();
}

// A graph records historical retrieval; exports describe the current frozen snapshot.
// Keep that distinction visible rather than implying a request ID identifies data.
let datasetLoad = 0;
async function loadDatasets(answerGraph) {
 const ticket = ++datasetLoad;
 const target = dialog.querySelector('#context-datasets');
 target.textContent = 'Loading dataset downloads…';
 try {
  const response = await fetch('/dataset-manifest.json', {cache: 'no-cache'});
  if (!response.ok) throw new Error('Manifest unavailable');
  const manifest = await response.json();
  if (ticket !== datasetLoad) return;
  const link = (url, title) => downloadPath(url) ? `<a href="${escape(url)}" download>${escape(title)}</a>` : '<span>Download unavailable</span>';
  target.innerHTML = `<p>${escape(manifest.note)}</p><p>${link(manifest.bundle?.url, 'Download all five datasets (ZIP)')} · <a href="/dataset-manifest.json" download>Download manifest (JSON)</a></p><p>Research snapshot SHA-256: <code>${escape(manifest.snapshot_sha256)}</code></p>` +
   Object.entries(manifest.tables).map(([name, table]) => {
    const nodes = nodesForTable(answerGraph?.nodes || [], manifest.database, name);
    const arns = [...new Set([table.aws_source?.table_arn, ...nodes.map(n => n.properties?.tableArn)].filter(Boolean))];
    return `<article><h4>${escape(name)} · ${Number(table.rows).toLocaleString()} rows</h4><p>Dataset ID: <code>${escape(table.id)}</code></p><p>${escape(table.description)}</p><p>${link(table.url, 'Download CSV')}</p>${table.aws_source?.table_arn ? `<p>AWS Glue table ARN: <code>${escape(table.aws_source.table_arn)}</code></p>` : ''}<details><summary>Source IDs and checksum${nodes.length ? ' · referenced in retrieved context' : ' · not identified in this retrieved context'}</summary>${arns.map(id => `<p>AWS Glue table ARN: <code>${escape(id)}</code></p>`).join('')}${nodes.map(n => `<p>Retrieved Context node ID: <code>${escape(n.id)}</code></p>`).join('')}<p>CSV SHA-256: <code>${escape(table.sha256)}</code></p></details></article>`;
   }).join('');
 } catch {
  if (ticket === datasetLoad) target.textContent = 'Dataset downloads are unavailable. Try reopening this window.';
 }
}

function renderRuleRoutes() {
 const target = dialog.querySelector('#context-rule-routes');
 if (!graph.rule_catalog) {
  target.innerHTML = '<p>This saved answer has no individual-rule retrieval record. Ask a new question to see how rules were selected.</p>';
  return;
 }
 const found = graph.rule_catalog.filter(rule => graph.nodes.some(n => n.id === rule.id));
 target.innerHTML = `<p>${found.length} of ${graph.rule_catalog.length} configured rules retrieved. A rule may have multiple routes. Question-based rule search returns at most three semantic matches; catalog lookups and one-hop relationships can add others.</p><div class="rule-route-list">` + graph.rule_catalog.map(rule => {
  const node = graph.nodes.find(n => n.id === rule.id);
  return `<article><strong>${escape(rule.name.replaceAll('_',' '))}</strong>${node ? badges(node) + `<details><summary>Scores and retrieval paths</summary>${provenanceHtml(node,graph.nodes,label)}<p>Entity ID: <code>${escape(node.id)}</code></p></details>` : '<p class="muted">Not retrieved in this bounded search. This does not mean the rule is irrelevant.</p>'}</article>`;
 }).join('') + '</div>';
}
