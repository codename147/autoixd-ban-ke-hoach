'use strict';

function moduleDestination(muc) {
  const workspace = muc.nhom === 'QS' ? 'qs' : muc.nhom === 'Nội nghiệp' ? 'noi-nghiep' : 'module';
  const id = 'module-mo-' + muc.id;
  return { workspace, id, hash: `#${workspace}/${id}` };
}

// Module con (gop_vao) chỉ thành tab con khi cha đang hiện, cùng tab và cha không gộp vào ai; ngược lại hiện như module thường.
function moduleParents(list) {
  const byId = new Map(list.map(muc => [muc.id, muc]));
  const parents = new Map();
  for (const muc of list) {
    const cha = byId.get(muc.gop_vao);
    if (cha && cha !== muc && !cha.gop_vao
        && moduleDestination(cha).workspace === moduleDestination(muc).workspace) parents.set(muc.id, cha.id);
  }
  return parents;
}

function resolveModuleRoute(requested, routes, moduleHashes, firstPage, defaultHash, waitingForCatalog) {
  const match = /^#(qs|noi-nghiep|module)\/module-mo-([a-z][a-z0-9_]{0,63})$/.exec(requested);
  let hash = routes.has(requested) ? requested : defaultHash;
  if (match && !routes.has(requested)) {
    const [, workspace, id] = match;
    hash = (workspace === 'module' && moduleHashes.get(id)) || firstPage(workspace);
  }
  return { hash, entryHash: waitingForCatalog && match ? requested : hash };
}

if (typeof module !== 'undefined') module.exports = { moduleDestination, moduleParents, resolveModuleRoute };
