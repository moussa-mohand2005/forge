// Parse supplied snapshots only. No scanned imports/config/plugins are loaded.
const fs = require('node:fs');
const ts = require('../../frontend/node_modules/typescript');
const sources = JSON.parse(fs.readFileSync(0, 'utf8'));
const results = {};

function missingVitestImports(sourceFile) {
  const options = { noLib: true, noResolve: true };
  const host = ts.createCompilerHost(options);
  host.getSourceFile = name => name === sourceFile.fileName ? sourceFile : undefined;
  const checker = ts.createProgram([sourceFile.fileName], options, host).getTypeChecker();
  const helpers = new Set(['afterAll', 'afterEach', 'beforeAll', 'beforeEach', 'describe', 'expect', 'it', 'suite', 'test', 'vi']);
  const missing = new Set();
  function visit(node) {
    const parent = node.parent;
    if (ts.isIdentifier(node) && helpers.has(node.text) && parent &&
        (ts.isCallExpression(parent) || ts.isPropertyAccessExpression(parent)) &&
        parent.expression === node && !checker.getSymbolAtLocation(node)) {
      missing.add(node.text);
    }
    ts.forEachChild(node, visit);
  }
  visit(sourceFile);
  return [...missing].sort();
}

for (const [path, text] of Object.entries(sources)) {
  const extension = path.toLowerCase().split('.').pop();
  const kind = ({tsx: ts.ScriptKind.TSX, jsx: ts.ScriptKind.JSX, js: ts.ScriptKind.JS, mjs: ts.ScriptKind.JS, cjs: ts.ScriptKind.JS})[extension] || ts.ScriptKind.TS;
  const sf = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, kind);
  if (sf.parseDiagnostics.length) {
    results[path] = {status: 'syntax_error', complexity: null, maintainability_index: null, sloc: null, standards: null,
      errors: sf.parseDiagnostics.map(d => ts.flattenDiagnosticMessageText(d.messageText, '\n'))};
    continue;
  }
  if (process.argv.includes('--generated-test')) {
    // Generated tests are initially placed beside the selected source file.
    // Only rewrite a relative import that explicitly names that source path.
    const extensionPattern = /\.(?:tsx?|[mc]ts|jsx?|[mc]js)$/i;
    const source = path.replace(/\\/g, '/').replace(/^\.\//, '').replace(extensionPattern, '');
    const sibling = './' + source.split('/').at(-1);
    let code = text;
    for (const node of [...sf.statements].reverse()) {
      if (!ts.isImportDeclaration(node) || !ts.isStringLiteral(node.moduleSpecifier)) continue;
      const specifier = node.moduleSpecifier;
      if (!/^\.{1,2}\//.test(specifier.text)) continue;
      const target = specifier.text.replace(/^(?:\.{1,2}\/)+/, '').replace(extensionPattern, '');
      if (target === source && source.includes('/')) {
        code = code.slice(0, specifier.getStart(sf)) + JSON.stringify(sibling) + code.slice(specifier.end);
      }
    }
    const missing = missingVitestImports(sf);
    if (missing.length) code = `import { ${missing.join(', ')} } from 'vitest';\n${code}`;
    results[path] = {code, errors: []};
    continue;
  }
  const complexity = [], standards = [];
  const functions = new Set([ts.SyntaxKind.FunctionDeclaration, ts.SyntaxKind.FunctionExpression, ts.SyntaxKind.ArrowFunction,
    ts.SyntaxKind.MethodDeclaration, ts.SyntaxKind.Constructor, ts.SyntaxKind.GetAccessor, ts.SyntaxKind.SetAccessor]);
  const branches = new Set([ts.SyntaxKind.IfStatement, ts.SyntaxKind.ForStatement, ts.SyntaxKind.ForInStatement,
    ts.SyntaxKind.ForOfStatement, ts.SyntaxKind.WhileStatement, ts.SyntaxKind.DoStatement, ts.SyntaxKind.CaseClause,
    ts.SyntaxKind.CatchClause, ts.SyntaxKind.ConditionalExpression]);
  function decisions(node) {
    if (functions.has(node.kind)) return 0; // nested functions measured separately
    let n = branches.has(node.kind) ? 1 : 0;
    if (ts.isBinaryExpression(node) && [ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(node.operatorToken.kind)) n++;
    ts.forEachChild(node, child => { n += decisions(child); });
    return n;
  }
  function finding(node, code, message) {
    standards.push({code, line: sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1, message});
  }
  function visit(node) {
    if (functions.has(node.kind) && node.body) {
      const value = 1 + decisions(node.body);
      const name = node.name ? node.name.getText(sf) : node.parent && ts.isVariableDeclaration(node.parent) ? node.parent.name.getText(sf) : '<anonymous>';
      complexity.push({name, line: sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1, complexity: value,
        rank: value <= 5 ? 'A' : value <= 10 ? 'B' : value <= 20 ? 'C' : value <= 30 ? 'D' : value <= 40 ? 'E' : 'F'});
    }
    if (node.kind === ts.SyntaxKind.AnyKeyword) finding(node, 'explicit-any', 'Explicit any weakens static type checking.');
    if (ts.isBinaryExpression(node) && [ts.SyntaxKind.EqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsToken].includes(node.operatorToken.kind)) finding(node, 'loose-equality', 'Prefer strict equality to implicit coercion.');
    if (ts.isVariableDeclarationList(node) && !(node.flags & (ts.NodeFlags.Let | ts.NodeFlags.Const))) finding(node, 'var-declaration', 'Prefer block-scoped let or const.');
    ts.forEachChild(node, visit);
  }
  visit(sf);
  // Token-level Halstead approximation. Ignore trivia, count identifiers/literals
  // as operands and remaining tokens as operators. No language-neutral claim.
  const operators = new Set(), operands = new Set(), sourceLines = new Set();
  let totalTokens = 0;
  function countTokens(node) {
    const children = node.getChildren(sf);
    if (children.length) { children.forEach(countTokens); return; }
    const token = node.kind;
    if (token === ts.SyntaxKind.EndOfFileToken) return;
    const value = node.getText(sf);
    if (!value.trim()) return;
    const operand = token === ts.SyntaxKind.Identifier || (token >= ts.SyntaxKind.FirstLiteralToken && token <= ts.SyntaxKind.LastLiteralToken);
    (operand ? operands : operators).add(value); totalTokens++;
    const start = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line;
    const end = sf.getLineAndCharacterOfPosition(Math.max(node.getStart(sf), node.end - 1)).line;
    for (let line = start; line <= end; line++) sourceLines.add(line);
  }
  countTokens(sf);
  const sloc = sourceLines.size;
  const volume = totalTokens * Math.log2(Math.max(1, operators.size + operands.size));
  const cyclomatic = complexity.reduce((sum, block) => sum + block.complexity, 0) || 1;
  const mi = volume > 0 && sloc > 0 ? Math.max(0, Math.min(100, (171 - 5.2 * Math.log(volume) - 0.23 * cyclomatic - 16.2 * Math.log(sloc)) * 100 / 171)) : 100;
  results[path] = {status: 'measured', complexity, maintainability_index: Number(mi.toFixed(4)), sloc, standards, errors: [],
    halstead_volume_proxy: volume, maintainability_method: 'VS-style MI with token-derived Halstead approximation; experimental, not Radon-equivalent'};
}
process.stdout.write(JSON.stringify({version: ts.version, files: results}));
