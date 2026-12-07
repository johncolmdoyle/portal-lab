/** Match explicit catalog identifiers, never a fuzzy description or model text. */
export function nodesForTable(nodes, database, table) {
  const suffix = `:table/${database}/${table}`;
  const decode = value => { try { return decodeURIComponent(String(value || '')); } catch { return ''; } };
  return nodes.filter(node => {
    const p = node.properties || {};
    return (p.databaseName === database && (p.name === table || p.tableName === table)) ||
      [p.tableArn, p.tableNodeId, node.id].some(value => decode(value).endsWith(suffix));
  });
}

/** Only build-generated, same-origin paths can become download links. */
export function downloadPath(value) {
  return /^\/dataset-[a-z_]+-[a-f0-9]{64}\.(csv|zip)$/.test(value || '') ? value : null;
}
