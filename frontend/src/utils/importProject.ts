export type ImportedFile = {
  file: File;
  path: string;
};

export type ImportedProject = {
  project: string;
  files: string[];
  selectedFile: string;
  code: string;
};

export const EMPTY_WORKSPACE_CODE = '// Empty workspace. Create your first file to get started.';

export function buildImportedProject(project: string, importedFiles: ImportedFile[]): ImportedProject {
  return {
    project,
    files: importedFiles.map(({ path }) => path).sort(),
    selectedFile: '',
    code: importedFiles.length > 0 ? '// Choose a file from the Explorer to preview it.' : EMPTY_WORKSPACE_CODE,
  };
}
