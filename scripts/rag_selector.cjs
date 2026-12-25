// Run the same TypeScript candidate collector as EditorWorkspace in one Node process.
const fs = require('node:fs');
const ts = require('../frontend/node_modules/typescript');
const { files, opened } = JSON.parse(fs.readFileSync(0, 'utf8'));
const modules = {};
for (const name of ['importResolution', 'projectContext']) {
  const source = fs.readFileSync(__dirname + '/../frontend/src/utils/' + name + '.ts', 'utf8');
  const {outputText} = ts.transpileModule(source, {compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022
  }});
  const exports = {};
  new Function('exports', 'require', outputText)(exports, key => modules[key]);
  modules['./' + name] = exports;
}
(async () => {
  const result = [];
  for (const path of opened) {
    const start = performance.now();
    const data = await modules['./projectContext'].collectContext(path, files[path], Object.keys(files), async p => files[p]);
    result.push({ms: performance.now()-start, candidates: data.files.map(f => ({
      ...f, kind: /(?:test|spec)/i.test(f.path) ? 'test' : /(?:config|package\.json|tsconfig)/i.test(f.path) ? 'config' : 'source'
    }))});
  }
  process.stdout.write(JSON.stringify(result));
})();
