/** Rendering helpers kept separate so provenance classifications can be unit tested. */
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const isRule = node => node.properties?.broader === 'portal_lab_analysis_rules';
export function retrievalKinds(node) {
 const routes = node.retrievals || [];
 return {
  question: routes.some(r => r.kind === 'search' && ['question','question_rules'].includes(r.purpose)),
  catalog: routes.some(r => r.kind === 'search' && ['rules_lookup','definitions_lookup'].includes(r.purpose)),
  relationship: routes.some(r => r.kind === 'relationship'),
 };
}
export function badges(node) {
 const kinds = retrievalKinds(node);
 const labels = [kinds.question && 'Question search match', kinds.catalog && 'Fixed catalog lookup', kinds.relationship && 'Via relationship'].filter(Boolean);
 return labels.length ? labels.map(label => `<span class="provenance-badge">${label}</span>`).join(' ') : '<span class="muted">Retrieval route not recorded</span>';
}
export function provenanceHtml(node, nodes, label) {
 if (!node.retrievals?.length) return '<p class="muted">This saved answer predates route tracking. Ask a new question to capture scores and paths.</p>';
 const name = id => label(nodes.find(n => n.id === id) || {id});
 const searches = (node.retrievals || []).filter(r => r.kind === 'search');
 const paths = (node.retrievals || []).filter(r => r.kind === 'relationship');
 return `<div class="context-provenance"><h4>Why this entity is here</h4>${badges(node)}<ul>` + searches.map(r =>
  `<li><strong>${['question','question_rules'].includes(r.purpose) ? 'Question search' : 'Fixed catalog lookup'}</strong> · ${escape(r.search_type)} · result #${escape(r.rank)} · score ${typeof r.score === 'number' ? escape(r.score) : 'not returned by AWS'}<br>Query: ${escape(r.query)}<details><summary>Search request ID</summary><code>${escape(r.request_id)}</code></details></li>`).join('') + '</ul>' + paths.map(r => {
   const seed = nodes.find(n => n.id === r.seed_id);
   const seedSearches = (seed?.retrievals || []).filter(s => s.kind === 'search');
   return `<div class="retrieval-path"><strong>Via relationship from ${escape(name(r.seed_id))}</strong><p>Depth: ${r.depth == null ? 'not returned by AWS' : escape(r.depth)} · traversal direction: ${escape(r.direction)}. No search score is assigned to this path.</p><ul>${(r.path || []).map(e => `<li>${escape(name(e.from))} → <strong>${escape(e.properties?.edgeType || e.properties?.type || 'relationship')}</strong> → ${escape(name(e.to))}</li>`).join('') || '<li>AWS returned no path edges; a path cannot be reconstructed.</li>'}</ul><p class="footnote">Arrows show stored edge direction. BOTH traversal can follow an edge in either direction.</p><details><summary>Seed searches and traversal request</summary>${seedSearches.map(s => `<p>${escape(s.purpose)}: ${escape(s.query)} · score ${typeof s.score === 'number' ? escape(s.score) : 'not returned'}</p>`).join('')}<p>Seed ID: <code>${escape(r.seed_id)}</code></p><p>Request ID: <code>${escape(r.request_id)}</code></p></details></div>`;
 }).join('') + '<p class="footnote">Scores are AWS search relevance values for the displayed query and search mode, not probabilities or evidence that a rule influenced the answer. Scores across different queries or modes should not be compared.</p></div>';
}
