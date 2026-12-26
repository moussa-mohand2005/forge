export type FileTreeNode =
  | { kind: 'file'; name: string; path: string }
  | { kind: 'folder'; name: string; path: string; children: FileTreeNode[] };

type FolderNode = Extract<FileTreeNode, { kind: 'folder' }>;

function sortNodes(nodes: FileTreeNode[]) {
  return nodes.sort((a, b) => {
    if (a.kind !== b.kind) return a.kind === 'folder' ? -1 : 1;
    return a.name.localeCompare(b.name, 'en');
  });
}

export function buildFileTree(paths: string[]): FileTreeNode[] {
  const root: FileTreeNode[] = [];

  for (const filePath of paths) {
    const segments = filePath.split('/').filter(Boolean);
    if (!segments.length) continue;
    let current = root;
    let folderPath = '';

    segments.forEach((segment, index) => {
      const path = folderPath ? `${folderPath}/${segment}` : segment;
      const isFile = index === segments.length - 1 && !filePath.endsWith('/');
      const existing = current.find((node) => node.name === segment);

      if (existing) {
        if (existing.kind === 'folder') current = existing.children;
        folderPath = path;
        return;
      }

      if (isFile) {
        current.push({ kind: 'file', name: segment, path });
      } else {
        const folder: FolderNode = { kind: 'folder', name: segment, path, children: [] };
        current.push(folder);
        current = folder.children;
      }
      folderPath = path;
    });
  }

  function sortRecursively(nodes: FileTreeNode[]): FileTreeNode[] {
    sortNodes(nodes);
    nodes.filter((node): node is FolderNode => node.kind === 'folder').forEach((node) => sortRecursively(node.children));
    return nodes;
  }

  return sortRecursively(root);
}
