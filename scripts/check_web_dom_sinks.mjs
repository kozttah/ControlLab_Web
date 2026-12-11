// Migration gate, not a sanitizer or a data-flow analysis. Keep the baseline
// exact; an existing entry is tracked technical debt, not a security verdict.
import { createHash } from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const requireWeb = createRequire(new URL("../web/package.json", import.meta.url));
const ts = requireWeb("typescript");

const markupProperties = new Set(["innerHTML", "outerHTML", "srcdoc"]);
const documentMarkupMethods = new Set(["write", "writeln"]);
const markupMethods = new Set([
  "insertAdjacentHTML", "createContextualFragment", "parseFromString",
  "setHTML", "setHTMLUnsafe", "parseHTML", "parseHTMLUnsafe",
]);
const writeOperators = new Set([
  ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken,
]);
const sourceFilePattern = /\.(?:[cm]?[jt]s|[jt]sx)$/i;
const omitDirs = new Set(["node_modules", "dist", ".git"]);

function unwrap(node) {
  while (node && (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) ||
    ts.isNonNullExpression(node) || ts.isTypeAssertionExpression(node) ||
    ts.isSatisfiesExpression(node))) node = node.expression;
  return node;
}

function constantString(node) {
  node = unwrap(node);
  if (!node) return;
  if (ts.isStringLiteralLike(node)) return node.text;
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    const left = constantString(node.left), right = constantString(node.right);
    if (left !== undefined && right !== undefined) return left + right;
  }
  if (ts.isTemplateExpression(node)) {
    let text = node.head.text;
    for (const span of node.templateSpans) {
      const part = constantString(span.expression);
      if (part === undefined) return;
      text += part + span.literal.text;
    }
    return text;
  }
}

function propertyAccess(node) {
  node = unwrap(node);
  if (ts.isPropertyAccessExpression(node)) return node.name.text;
  if (ts.isElementAccessExpression(node)) return constantString(node.argumentExpression);
}

function propertyName(node) {
  if (!node) return;
  if (ts.isIdentifier(node) || ts.isStringLiteralLike(node)) return node.text;
  if (ts.isComputedPropertyName(node)) return constantString(node.expression);
}

function identifierOrProperty(node) {
  node = unwrap(node);
  return ts.isIdentifier(node) ? node.text : propertyAccess(node);
}

function assignedProperties(node, result = []) {
  node = unwrap(node);
  if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
    const name = propertyAccess(node);
    if (markupProperties.has(name)) result.push(name);
  } else if (ts.isArrayLiteralExpression(node)) {
    for (const item of node.elements) assignedProperties(item, result);
  } else if (ts.isObjectLiteralExpression(node)) {
    for (const prop of node.properties) {
      if (ts.isPropertyAssignment(prop)) assignedProperties(prop.initializer, result);
      if (ts.isSpreadAssignment(prop)) assignedProperties(prop.expression, result);
    }
  } else if (ts.isSpreadElement(node)) {
    assignedProperties(node.expression, result);
  } else if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken) {
    // Default values inside assignment patterns.
    assignedProperties(node.left, result);
  }
  return result;
}

function sinkKinds(node) {
  if (ts.isBinaryExpression(node) &&
      node.operatorToken.kind >= ts.SyntaxKind.FirstAssignment &&
      node.operatorToken.kind <= ts.SyntaxKind.LastAssignment) {
    return assignedProperties(node.left).map((prop) => "write:" + prop);
  }
  if (ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node)) {
    if (writeOperators.has(node.operator)) return assignedProperties(node.operand).map((prop) => "write:" + prop);
  }
  if (ts.isPropertyAssignment(node) || ts.isShorthandPropertyAssignment(node)) {
    const prop = propertyName(node.name);
    if (markupProperties.has(prop) &&
        !(ts.isPropertyAssignment(node) && assignedProperties(node.initializer).length)) return ["literal:" + prop];
  }
  if (ts.isBindingElement(node) && ts.isObjectBindingPattern(node.parent)) {
    const member = propertyName(node.propertyName ?? node.name);
    const binding = node.parent.parent;
    const source = ts.isVariableDeclaration(binding) ? binding.initializer
      : ts.isBindingElement(binding) ? binding.initializer : undefined;
    if (markupMethods.has(member) ||
        (documentMarkupMethods.has(member) && source && identifierOrProperty(source) === "document")) {
      return ["reference:" + member];
    }
  }
  if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
    const member = propertyAccess(node);
    if (markupMethods.has(member) ||
        (documentMarkupMethods.has(member) && identifierOrProperty(node.expression) === "document")) {
      return ["reference:" + member];
    }
  }
  if (ts.isCallExpression(node)) {
    const target = unwrap(node.expression);
    if (!(ts.isPropertyAccessExpression(target) || ts.isElementAccessExpression(target))) return [];
    const member = propertyAccess(target);
    if (member === "setAttribute" || member === "setAttributeNS") {
      const name = constantString(node.arguments[member === "setAttributeNS" ? 1 : 0])?.toLowerCase();
      if (name === "srcdoc" || /^on[a-z]/.test(name ?? "")) return ["attribute:" + name];
    }
    const receiver = identifierOrProperty(target.expression);
    if ((receiver === "Reflect" && (member === "set" || member === "defineProperty")) ||
        (receiver === "Object" && member === "defineProperty")) {
      const prop = constantString(node.arguments[1]);
      if (markupProperties.has(prop)) return [member + ":" + prop];
    }
  }
  return [];
}

function owner(node) {
  const nodes = [];
  for (let p = node.parent; p; p = p.parent) {
    if (ts.isMethodDeclaration(p) || ts.isFunctionDeclaration(p) || ts.isClassDeclaration(p) ||
        ts.isVariableDeclaration(p) || ts.isPropertyDeclaration(p)) {
      // Include named containers; anonymous callbacks inherit their scope.
      const name = propertyName(p.name);
      if (name !== undefined) nodes.unshift(name);
    }
  }
  return nodes.join(".") || "(module)";
}

function tokenTree(node, source) {
  return node.getChildren(source).flatMap((child) =>
    child.kind <= ts.SyntaxKind.LastToken
      ? [[child.kind, child.getText(source)]]
      : ts.isJSDoc(child) ? [] : tokenTree(child, source),
  );
}

export function collectDomSinks(file, code) {
  const source = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true);
  if (source.parseDiagnostics.length) throw new Error("Cannot parse browser source: " + file);
  const results = [];
  function walk(node) {
    for (const kind of sinkKinds(node)) {
      let evidence = node;
      // Include arguments in fingerprints for direct calls, not just the callee.
      while (evidence.parent && unwrap(evidence.parent) === node && evidence.parent !== evidence) {
        evidence = evidence.parent;
      }
      if (kind.startsWith("reference:") && evidence.parent && ts.isCallExpression(evidence.parent) &&
          evidence.parent.expression === evidence) evidence = evidence.parent;
      const fingerprint = createHash("sha256").update(JSON.stringify(tokenTree(evidence, source))).digest("hex");
      results.push({ file, owner: owner(node), kind, fingerprint,
        line: source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1 });
    }
    ts.forEachChild(node, walk);
  }
  walk(source);
  return results;
}

export function scanWebSources(repoRoot) {
  const results = [];
  function walk(dir) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      const filename = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (!omitDirs.has(entry.name)) walk(filename);
      } else if (entry.isFile() && sourceFilePattern.test(entry.name) && !/\.d\.[cm]?ts$/i.test(entry.name)) {
        const name = path.relative(repoRoot, filename).split(path.sep).join("/");
        results.push(...collectDomSinks(name, fs.readFileSync(filename, "utf8")));
      }
    }
  }
  walk(path.join(repoRoot, "web"));
  return results;
}

export const baselineKey = ({ file, owner, kind, fingerprint }) =>
  JSON.stringify([file, owner, kind, fingerprint]);

export function compareDomBaseline(findings, baseline) {
  const allowed = new Map();
  for (const finding of baseline) {
    const key = baselineKey(finding);
    if (!finding.file || !finding.owner || !finding.kind || !/^[\da-f]{64}$/.test(finding.fingerprint)) {
      throw new Error("Invalid DOM sink baseline entry: " + key);
    }
    const records = allowed.get(key) ?? [];
    records.push(finding);
    allowed.set(key, records);
  }
  const added = [];
  for (const finding of findings) {
    const records = allowed.get(baselineKey(finding));
    if (!records?.length) added.push(finding);
    else records.pop();
  }
  return { added, removed: [...allowed.values()].flat() };
}

function run() {
  const root = fileURLToPath(new URL("..", import.meta.url));
  const { entries } = JSON.parse(fs.readFileSync(new URL("./web-dom-sinks-baseline.json", import.meta.url), "utf8"));
  const findings = scanWebSources(root);
  const { added, removed } = compareDomBaseline(findings, entries);
  if (added.length || removed.length) {
    for (const item of added) console.error(`${item.file}:${item.line} new ${item.kind} in ${item.owner}`);
    for (const item of removed) console.error(`${item.file} old ${item.kind} in ${item.owner} no longer matches (${item.fingerprint})`);
    console.error("Use textContent / createElement for untrusted values; review any compiler fingerprint change explicitly.");
    process.exitCode = 1;
  } else {
    console.log(`DOM sink inventory matched: ${findings.length} tracked legacy sites, no new ones.`);
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) run();
