import test from 'node:test';
import assert from 'node:assert/strict';
import {nodesForTable, downloadPath} from '../static/dataset-downloads.mjs';

test('maps explicit table IDs including encoded Context IDs, not description mentions', () => {
 const arn = 'arn:aws:glue:us-east-1:123456789012:table/portal_lab_context/game_logs';
 const nodes = [{id:'table', properties:{tableArn:arn}}, {id:'column', properties:{tableNodeId:'glueTable:'+arn}}, {id:encodeURIComponent('glueTable:'+arn)}, {id:'wrong',properties:{description:arn}}, {id:'other',properties:{tableArn:arn+'_extra'}}];
 assert.deepEqual(nodesForTable(nodes, 'portal_lab_context', 'game_logs'), nodes.slice(0,3));
});
test('only generated same-origin download filenames become links', () => {
 const path = '/dataset-game_logs-'+'a'.repeat(64)+'.csv';
 assert.equal(downloadPath(path), path);
 for (const bad of ['https://evil.example'+path, '//evil.example/data', '/dataset-../private.csv', 'javascript:alert(1)', null]) assert.equal(downloadPath(bad), null);
});
