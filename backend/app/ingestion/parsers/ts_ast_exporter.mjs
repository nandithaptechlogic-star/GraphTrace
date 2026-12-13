/**
 * TypeScript / JavaScript AST exporter for CogniVex using the TypeScript Compiler API.
 * Reads JSON { rel, language, code } from stdin and writes structured AST extraction to stdout.
 */
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const require = createRequire(import.meta.url);

function loadTypeScript() {
  const candidates = [
    path.resolve(__dirname, '../../../../frontend/node_modules/typescript'),
    'typescript',
  ];
  for (const cand of candidates) {
    try {
      return require(cand);
    } catch {
      // try next
    }
  }
  throw new Error('TypeScript compiler package not found.');
}

const ts = loadTypeScript();

function getScriptKind(rel, language) {
  const ext = path.extname(rel).toLowerCase();
  if (ext === '.tsx') return ts.ScriptKind.TSX;
  if (ext === '.ts' || language === 'TypeScript') return ts.ScriptKind.TS;
  if (ext === '.jsx') return ts.ScriptKind.JSX;
  return ts.ScriptKind.JS;
}

function lineOf(sf, pos) {
  return sf.getLineAndCharacterOfPosition(pos).line + 1;
}

function sliceLines(lines, startLine, endLine) {
  const s = Math.max(1, startLine);
  const e = Math.min(lines.length, Math.max(s, endLine));
  return lines.slice(s - 1, Math.min(e, s + 19)).join('\n');
}

function exprText(sf, node) {
  if (!node) return '';
  if (ts.isIdentifier(node)) return node.text;
  if (ts.isPropertyAccessExpression(node)) {
    const left = exprText(sf, node.expression);
    return left ? `${left}.${node.name.text}` : node.name.text;
  }
  if (node.kind === ts.SyntaxKind.ThisKeyword) return 'this';
  return '';
}

function extract(rel, language, code) {
  const sf = ts.createSourceFile(
    rel || 'module.ts',
    code,
    ts.ScriptTarget.Latest,
    true,
    getScriptKind(rel, language),
  );
  const lines = code.split(/\r?\n/);

  const imports = [];
  const classes = [];
  const functions = [];
  const endpoints = [];
  const apiCalls = [];
  const dynamicCalls = [];
  const variables = [];
  const sqlRefs = [];

  const HTTP_METHODS = new Set(['get', 'post', 'put', 'delete', 'patch', 'options', 'head']);
  const MONGO_READ_METHODS = new Set(['find', 'findOne', 'findById', 'countDocuments', 'aggregate', 'exists', 'distinct']);
  const MONGO_WRITE_METHODS = new Set([
    'create', 'insertMany', 'save', 'updateOne', 'updateMany', 'findOneAndUpdate', 'findByIdAndUpdate', 'deleteOne', 'deleteMany', 'findOneAndDelete', 'findByIdAndDelete',
  ]);
  const declaredModels = new Set();

  function findChainedRoutePath(expr) {
    let cur = expr;
    let guard = 0;
    while (cur && ts.isCallExpression(cur) && guard++ < 8) {
      if (ts.isPropertyAccessExpression(cur.expression) && cur.expression.name.text === 'route') {
        const arg0 = cur.arguments?.[0];
        if (arg0 && ts.isStringLiteralLike(arg0) && arg0.text.startsWith('/')) {
          return arg0.text;
        }
      }
      if (ts.isPropertyAccessExpression(cur.expression)) {
        cur = cur.expression.expression;
      } else {
        break;
      }
    }
    return null;
  }

  function scanCall(callNode, enclosingFnName = null) {
    const ln = lineOf(sf, callNode.getStart(sf));
    const callee = callNode.expression;

    // Detect dynamic import(...)
    if (callee.kind === ts.SyntaxKind.ImportKeyword) {
      const arg = callNode.arguments?.[0];
      if (arg && ts.isStringLiteralLike(arg)) {
        imports.push({ module: arg.text, line: ln, kind: 'dynamic_import' });
      } else {
        dynamicCalls.push({ expression: callNode.getText(sf).slice(0, 80), line: ln, kind: 'dynamic_import' });
      }
      return null;
    }

    // Detect require('...')
    if (ts.isIdentifier(callee) && callee.text === 'require' && callNode.arguments?.length === 1) {
      const arg = callNode.arguments[0];
      if (ts.isStringLiteralLike(arg)) {
        imports.push({ module: arg.text, line: ln, kind: 'require' });
        return null;
      }
    }

    // Detect Express routes: app.get('/path', ...) AND chained router.route('/path').get(...).post(...)
    if (ts.isPropertyAccessExpression(callee)) {
      const mname = callee.name.text.toLowerCase();
      if (HTTP_METHODS.has(mname) && callNode.arguments?.length >= 1) {
        const firstArg = callNode.arguments[0];
        if (ts.isStringLiteralLike(firstArg) && firstArg.text.startsWith('/')) {
          const handlerArg = callNode.arguments[callNode.arguments.length - 1];
          const handlerName = exprText(sf, handlerArg) || `${mname.toUpperCase()} ${firstArg.text}`;
          endpoints.push({
            method: mname.toUpperCase(),
            path: firstArg.text,
            handler: handlerName,
            line: ln,
          });
        } else {
          const chainedPath = findChainedRoutePath(callee.expression);
          if (chainedPath) {
            const handlerArg = callNode.arguments[callNode.arguments.length - 1];
            const handlerName = exprText(sf, handlerArg) || `${mname.toUpperCase()} ${chainedPath}`;
            endpoints.push({
              method: mname.toUpperCase(),
              path: chainedPath,
              handler: handlerName,
              line: ln,
            });
          }
        }
      }
      // Detect Mongoose model declarations: mongoose.model('Client', schema)
      if (callee.name.text === 'model' && callNode.arguments?.length >= 2 && ts.isStringLiteralLike(callNode.arguments[0])) {
        const modelName = callNode.arguments[0].text.trim().toUpperCase();
        if (modelName) {
          declaredModels.add(modelName);
          sqlRefs.push({ operation: 'WRITES', table: modelName, line: ln, function: enclosingFnName || '' });
        }
      }
      // Detect Mongoose queries on a known or capitalized Model identifier (`Client.find(...)`)
      const obj = exprText(sf, callee.expression);
      const rawMethod = callee.name.text;
      if (obj && (declaredModels.has(obj.toUpperCase()) || /^[A-Z][A-Za-z0-9_]+$/.test(obj))) {
        if (MONGO_READ_METHODS.has(rawMethod)) {
          sqlRefs.push({ operation: 'READS', table: obj.toUpperCase(), line: ln, function: enclosingFnName || '' });
        } else if (MONGO_WRITE_METHODS.has(rawMethod)) {
          sqlRefs.push({ operation: 'WRITES', table: obj.toUpperCase(), line: ln, function: enclosingFnName || '' });
        }
      }
      // Detect axios.get('/api/...')
      if (obj === 'axios' && HTTP_METHODS.has(mname) && callNode.arguments?.length >= 1) {
        const urlArg = callNode.arguments[0];
        if (ts.isStringLiteralLike(urlArg) && urlArg.text.startsWith('/')) {
          apiCalls.push({ path: urlArg.text.split('?')[0], line: ln });
        }
      }
    }

    // Detect model('Client', schema) direct call
    if (ts.isIdentifier(callee) && callee.text === 'model' && callNode.arguments?.length >= 2 && ts.isStringLiteralLike(callNode.arguments[0])) {
      const modelName = callNode.arguments[0].text.trim().toUpperCase();
      if (modelName) {
        declaredModels.add(modelName);
        sqlRefs.push({ operation: 'WRITES', table: modelName, line: ln, function: enclosingFnName || '' });
      }
    }

    // Detect fetch('/api/...')
    if (ts.isIdentifier(callee) && callee.text === 'fetch' && callNode.arguments?.length >= 1) {
      const urlArg = callNode.arguments[0];
      if (ts.isStringLiteralLike(urlArg) && urlArg.text.startsWith('/')) {
        apiCalls.push({ path: urlArg.text.split('?')[0], line: ln });
      } else if (ts.isTemplateExpression(urlArg) && urlArg.head.text.startsWith('/')) {
        apiCalls.push({ path: urlArg.head.text.split('?')[0], line: ln });
      }
    }

    // Element access call obj[key]() or chained call fn()() -> dynamic unresolved
    if (ts.isElementAccessExpression(callee) || ts.isCallExpression(callee)) {
      dynamicCalls.push({ expression: callee.getText(sf).slice(0, 80), line: ln, kind: 'dynamic_call' });
      return null;
    }

    const fullTarget = exprText(sf, callee);
    if (!fullTarget) return null;
    const short = fullTarget.split('.').pop();
    return { target: short, fullTarget, line: ln };
  }

  function collectCallsInNode(rootNode, skipNestedFns = true, enclosingFnName = null) {
    const calls = [];
    const seen = new Set();
    function visit(n) {
      if (
        skipNestedFns &&
        n !== rootNode &&
        (ts.isFunctionDeclaration(n) ||
          ts.isFunctionExpression(n) ||
          ts.isArrowFunction(n) ||
          ts.isMethodDeclaration(n))
      ) {
        return;
      }
      if (ts.isCallExpression(n)) {
        const c = scanCall(n, enclosingFnName);
        if (c) {
          const key = `${c.fullTarget}:${c.line}`;
          if (!seen.has(key)) {
            seen.add(key);
            calls.push(c);
          }
        }
      }
      ts.forEachChild(n, visit);
    }
    ts.forEachChild(rootNode, visit);
    return calls;
  }

  function paramNames(fnNode) {
    return (fnNode.parameters || [])
      .map((p) => (ts.isIdentifier(p.name) ? p.name.text : p.name.getText(sf)))
      .slice(0, 12);
  }

  function hasAsyncModifier(node) {
    return Boolean(node.modifiers?.some((m) => m.kind === ts.SyntaxKind.AsyncKeyword));
  }

  function walkBody(container, scopePrefix = '', className = null) {
    ts.forEachChild(container, (node) => {
      if (ts.isImportDeclaration(node)) {
        const modSpec = ts.isStringLiteralLike(node.moduleSpecifier) ? node.moduleSpecifier.text : '';
        if (modSpec) {
          const ln = lineOf(sf, node.getStart(sf));
          const names = [];
          const clause = node.importClause;
          if (clause) {
            if (clause.name) {
              names.push({ name: 'default', alias: clause.name.text });
            }
            if (clause.namedBindings) {
              if (ts.isNamespaceImport(clause.namedBindings)) {
                names.push({ name: '*', alias: clause.namedBindings.name.text });
              } else if (ts.isNamedImports(clause.namedBindings)) {
                for (const el of clause.namedBindings.elements) {
                  names.push({
                    name: el.propertyName ? el.propertyName.text : el.name.text,
                    alias: el.name.text,
                  });
                }
              }
            }
          }
          imports.push({ module: modSpec, line: ln, kind: 'import', names });
        }
        return;
      }

      if (ts.isClassDeclaration(node) && node.name) {
        const cname = node.name.text;
        const startLine = lineOf(sf, node.getStart(sf));
        const endLine = lineOf(sf, node.getEnd());
        const bases = [];
        for (const hc of node.heritageClauses || []) {
          for (const ty of hc.types || []) {
            const b = exprText(sf, ty.expression);
            if (b) bases.push(b);
          }
        }
        classes.push({
          name: cname,
          bases,
          startLine,
          endLine,
          snippet: sliceLines(lines, startLine, endLine),
        });
        for (const member of node.members || []) {
          if (ts.isMethodDeclaration(member) && member.name) {
            const mname = ts.isIdentifier(member.name) ? member.name.text : member.name.getText(sf);
            const ms = lineOf(sf, member.getStart(sf));
            const me = lineOf(sf, member.getEnd());
            const qual = `${cname}.${mname}`;
            functions.push({
              name: mname,
              qualifiedName: qual,
              className: cname,
              isAsync: hasAsyncModifier(member),
              params: paramNames(member),
              startLine: ms,
              endLine: me,
              snippet: sliceLines(lines, ms, me),
              calls: collectCallsInNode(member, true, qual),
            });
            if (member.body) walkBody(member.body, qual, cname);
          }
        }
        return;
      }

      if (ts.isFunctionDeclaration(node) && node.name) {
        const fname = node.name.text;
        const qual = scopePrefix ? `${scopePrefix}.${fname}` : fname;
        const startLine = lineOf(sf, node.getStart(sf));
        const endLine = lineOf(sf, node.getEnd());
        functions.push({
          name: fname,
          qualifiedName: qual,
          className,
          isAsync: hasAsyncModifier(node),
          params: paramNames(node),
          startLine,
          endLine,
          snippet: sliceLines(lines, startLine, endLine),
          calls: collectCallsInNode(node, true, qual),
        });
        if (node.body) walkBody(node.body, qual, className);
        return;
      }

      if (ts.isVariableStatement(node)) {
        for (const decl of node.declarationList.declarations) {
          if (!ts.isIdentifier(decl.name)) continue;
          const vname = decl.name.text;
          const init = decl.initializer;
          if (init && (ts.isArrowFunction(init) || ts.isFunctionExpression(init))) {
            const qual = scopePrefix ? `${scopePrefix}.${vname}` : vname;
            const startLine = lineOf(sf, node.getStart(sf));
            const endLine = lineOf(sf, init.getEnd());
            functions.push({
              name: vname,
              qualifiedName: qual,
              className,
              isAsync: hasAsyncModifier(init),
              params: paramNames(init),
              startLine,
              endLine,
              snippet: sliceLines(lines, startLine, endLine),
              calls: collectCallsInNode(init, true, qual),
            });
            if (init.body) walkBody(init.body, qual, className);
          } else if (init && ts.isCallExpression(init)) {
            scanCall(init);
          } else if (!scopePrefix && /^[A-Z][A-Z0-9_]{1,}$/.test(vname)) {
            variables.push({ name: vname, startLine: lineOf(sf, decl.getStart(sf)) });
          }
        }
        return;
      }

      if (ts.isCallExpression(node)) {
        scanCall(node);
      }

      walkBody(node, scopePrefix, className);
    });
  }

  walkBody(sf, '', null);

  return {
    extractionMethod: 'typescript-compiler-api',
    imports,
    classes,
    functions,
    endpoints,
    apiCalls,
    dynamicCalls,
    sqlRefs,
    variables: variables.slice(0, 40),
    syntaxDiagnostics: (sf.parseDiagnostics || []).slice(0, 10).map((d) => ({
      message: ts.flattenDiagnosticMessageText(d.messageText, ' '),
      line: lineOf(sf, d.start || 0),
    })),
  };
}

const raw = fs.readFileSync(0, 'utf-8');
const input = JSON.parse(raw);
const out = extract(input.rel || 'module.ts', input.language || 'TypeScript', input.code || '');
process.stdout.write(JSON.stringify(out));
