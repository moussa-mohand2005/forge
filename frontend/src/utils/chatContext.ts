import type { ContextFile } from './projectContext';

export function buildChatContext(selectedFile: string, code: string, contextFiles: ContextFile[]) {
  if (!selectedFile) return {};
  return {
    file_path: selectedFile,
    file_content: code || undefined,
    context_files: contextFiles,
  };
}
