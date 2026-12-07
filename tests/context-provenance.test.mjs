import test from 'node:test';
import assert from 'node:assert/strict';
import {retrievalKinds, provenanceHtml, isRule} from '../static/context-provenance.mjs';
const label = node => node.properties?.name || node.id;

test('catalog lookups are never mislabeled as matches to the question', () => {
 assert.deepEqual(retrievalKinds({retrievals:[{kind:'search', purpose:'rules_lookup'}]}), {question:false,catalog:true,relationship:false});
 assert.deepEqual(retrievalKinds({retrievals:[{kind:'search',purpose:'question_rules'},{kind:'relationship'}]}), {question:true,catalog:false,relationship:true});
 assert.equal(isRule({properties:{broader:'portal_lab_analysis_rules'}}), true);
});
test('shows zero and missing scores accurately, preserves paths and escapes text', () => {
 const node = {id:'r',retrievals:[{kind:'search',purpose:'question',query:'<img src=x>',search_type:'AUTO',score:0,rank:1}, {kind:'relationship',seed_id:'s',direction:'BOTH',depth:1,path:[{from:'r',to:'s',properties:{edgeType:'RELATED_TO'}}]}]};
 const html = provenanceHtml(node,[node,{id:'s'}],label);
 assert.ok(html.includes('score 0'));
 assert.ok(html.includes('&lt;img src=x&gt;'));
 assert.ok(!html.includes('<img'));
 assert.ok(html.includes('r → <strong>RELATED_TO</strong> → s'));
 assert.ok(html.includes('No search score is assigned'));
 assert.ok(provenanceHtml({retrievals:[{kind:'search'}]},[],label).includes('not returned by AWS'));
 assert.ok(provenanceHtml({id:'old'},[],label).includes('predates route tracking'));
});
