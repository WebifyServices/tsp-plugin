"use strict";
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const posix = path.posix;
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const { files, compiler, version, config } = input;
const configs = new Set();
const declarations = new Map();
const entities = [],
	relationships = [],
	diagnostics = [];
let omitted = 0;
const warn = (code, message) => {
	if (diagnostics.length < 256) diagnostics.push({ code, message });
	else omitted++;
};
const fail = (error) => {
	throw new Error(error);
};
const key = (text) =>
	Array.from(text).length <= 512
		? text
		: Array.from(text).slice(0, 447).join("") +
			"~" +
			crypto.createHash("sha256").update(text).digest("hex");
const root = "/source/";
const libraries = "/compiler/";
const relative = (file) => posix.normalize(file).slice(root.length);
const blocked = new Set(input.blocked.map((file) => root + file));
const candidates = [...Object.keys(files), ...input.blocked];
const dirs = new Set(blocked);
for (const file of candidates) {
	let current = posix.dirname(root + file);
	while (current.startsWith("/source") && !dirs.has(current)) {
		dirs.add(current);
		current = posix.dirname(current);
	}
}
const dependencies = require("./dependencies.cjs")(input, warn);
const { installed, missing, paths } = dependencies;
function read(file, issuer) {
	file = posix.normalize(file);
	if (file.startsWith(libraries) && /^lib[\w.-]*\.d\.ts$/.test(file.slice(libraries.length))) {
		const lib = path.join(path.dirname(compiler), file.slice(libraries.length));
		if (fs.existsSync(lib)) return fs.readFileSync(lib, "utf8");
	}
	if (!file.startsWith(root)) return;
	if (declarations.has(file)) return declarations.get(file).text;
	const name = relative(file);
	if (Object.hasOwn(files, name)) return files[name];
	return installed(name, issuer);
}
function project(ts) {
	let incomplete = false;
	const resolved = new Set();
	const host = {
		useCaseSensitiveFileNames: true,
		getCurrentDirectory: () => "/source",
		fileExists: (file) => read(file) !== undefined,
		readFile(file) {
			const source = read(file);
			if (
				source !== undefined &&
				file.startsWith(root) &&
				Object.hasOwn(files, relative(file)) &&
				!file.endsWith("/package.json")
			)
				configs.add(relative(file));
			return source;
		},
		readDirectory(dir, extensions, excludes, includes, depth) {
			const { excludePattern } = ts.getFileMatcherPatterns(
				dir,
				excludes,
				includes,
				true,
				"/source",
			);
			const excluded = excludePattern && new RegExp(excludePattern);
			const matches = ts.matchFiles(
				dir,
				extensions,
				excludes,
				includes,
				true,
				"/source",
				depth,
				(base) => {
					if (blocked.has(base) && !excluded?.test(base + "/")) incomplete = true;
					const prefix = base + "/";
					const entries = { files: [], directories: [] };
					for (const name of candidates) {
						const file = root + name;
						if (file.startsWith(prefix) && !file.slice(prefix.length).includes("/"))
							entries.files.push(file.slice(prefix.length));
					}
					for (const folder of dirs)
						if (posix.dirname(folder) === base)
							entries.directories.push(posix.basename(folder));
					return entries;
				},
				(file) => file,
			);
			return matches.filter((file) => {
				if (!blocked.has(file)) return true;
				incomplete = true;
				return false;
			});
		},
		includeWorkspace(folder) {
			resolved.add(folder);
		},
		onUnRecoverableConfigFileDiagnostic() {
			fail("config");
		},
	};
	const parsed = ts.getParsedCommandLineOfConfigFile(root + config, {}, host);
	if (!parsed || parsed.errors.length || parsed.projectReferences?.length) fail("config");
	let directory = posix.dirname(root + config);
	while (directory.startsWith("/source") && !host.fileExists(directory + "/package.json"))
		directory = posix.dirname(directory);
	if (!directory.startsWith("/source")) fail("config");
	const pkg = JSON.parse(read(directory + "/package.json"));
	if (typeof pkg.name !== "string" || !pkg.name) fail("config");
	const entries = [];
	function endpoint(subpath, target) {
		if (target === null) return;
		if (typeof target === "object" && !Array.isArray(target)) {
			if (target.types) return endpoint(subpath, target.types);
			const options = [...new Set(Object.values(target))];
			if (options.length === 1) return endpoint(subpath, options[0]);
		}
		if (
			typeof target !== "string" ||
			!/^(\.\/[^*]+|\.)$/.test(subpath) ||
			!target.startsWith("./") ||
			target.includes("*") ||
			target.split("/").includes("..")
		) {
			warn("ambiguous_binding", "A package export has ambiguous conditions or a wildcard.");
			return;
		}
		const file = posix.join(directory, target);
		if (!file.startsWith(directory + "/") || file.includes("/node_modules/")) fail("config");
		if (!host.fileExists(file)) {
			warn("missing_input", "A declared entry point is missing from this commit.");
			return;
		}
		entries.push([subpath, file]);
	}
	if (pkg.exports !== undefined) {
		if (
			pkg.exports &&
			typeof pkg.exports === "object" &&
			Object.keys(pkg.exports).some((k) => k.startsWith("."))
		) {
			for (const [name, target] of Object.entries(pkg.exports)) endpoint(name, target);
		} else endpoint(".", pkg.exports);
	} else {
		const target = pkg.types || pkg.typings || pkg.main;
		if (!target) fail("config");
		endpoint(".", target.startsWith("./") ? target : "./" + target);
	}
	const compilerHost = {
		...host,
		readFile: (file) => read(file),
		realpath(file) {
			const resolved = file.startsWith(root) && paths.get(relative(file));
			return resolved ? root + resolved : file;
		},
		useCaseSensitiveFileNames: () => true,
		getDefaultLibFileName: (options) => libraries + ts.getDefaultLibFileName(options),
		getCanonicalFileName: (file) => file,
		getNewLine: () => "\n",
		getSourceFile(file, language) {
			const text = read(file);
			return text === undefined ? undefined : ts.createSourceFile(file, text, language, true);
		},
		writeFile() {
			fail("config");
		},
	};
	require("./workspaces.cjs")(
		ts,
		input,
		root,
		host,
		compilerHost,
		declarations,
		dependencies,
		read,
	);
	const program = ts.createProgram(
		[...new Set([...parsed.fileNames, ...entries.map((e) => e[1])])],
		{ ...parsed.options, noEmit: true, plugins: [], types: parsed.options.types || [] },
		compilerHost,
	);
	const errors = ts
		.getPreEmitDiagnostics(program)
		.filter((d) => d.category === ts.DiagnosticCategory.Error);
	for (const error of errors) {
		if ([2307, 2792, 7016, 2688].includes(error.code)) {
			const specifier = ts
				.flattenDiagnosticMessageText(error.messageText, " ")
				.match(/'([^']+)'/)?.[1];
			if (specifier) missing(specifier);
		}
	}
	if (errors.length) warn("parse_failure", "The compiler reported errors in this project.");
	for (const file of blocked) {
		for (
			let folder = posix.dirname(file);
			folder.startsWith(root);
			folder = posix.dirname(folder)
		)
			if (resolved.has(folder)) incomplete = true;
	}
	const blockedLinks = incomplete || parsed.fileNames.some((file) => blocked.has(file));
	if (blockedLinks)
		warn(
			"incomplete_links",
			"The project or a resolved workspace contains links or submodules.",
		);
	collect(ts, program, pkg.name, entries, errors, blockedLinks);
}

function collect(ts, program, pkg, entries, errors, blockedLinks) {
	const checker = program.getTypeChecker();
	const ids = { type: new Map(), value: new Map() };
	const pending = [];
	const resolve = (symbol) =>
		symbol && symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
	const local = (node) => {
		const file = node.getSourceFile().fileName;
		return (
			file.startsWith(root) &&
			(Object.hasOwn(files, relative(file)) || declarations.has(file))
		);
	};
	const position = (node) => {
		const file = node.getSourceFile();
		const generated = declarations.get(file.fileName);
		if (generated) return { path: relative(generated.source) };
		const mark = file.getLineAndCharacterOfPosition(node.getStart());
		return { path: relative(file.fileName), line: mark.line + 1, column: mark.character + 1 };
	};
	const kind = (node) =>
		ts.isFunctionDeclaration(node)
			? "function"
			: ts.isClassDeclaration(node)
				? "class"
				: ts.isInterfaceDeclaration(node)
					? "interface"
					: ts.isTypeAliasDeclaration(node)
						? "alias"
						: "other";
	const link = (kind, from_id, to_id) => {
		if (relationships.length >= 500000) fail("limit");
		relationships.push({ kind, from_id, to_id });
	};
	const { bindingName, typeText } = require("./typescript_signatures.cjs")(ts, checker, key);
	const { complete, syntactic } = require("./export_inventory.cjs")(
		ts,
		program,
		checker,
		errors,
		blockedLinks,
	);
	const hasSyntaxError = (list) =>
		syntactic.has(undefined) || list.some((n) => n && syntactic.has(n.getSourceFile?.()));
	for (const [subpath, file] of entries) {
		const source = program.getSourceFile(file);
		const module = source && checker.getSymbolAtLocation(source);
		if (!module) {
			warn("unresolved_reference", "A public entry point could not be resolved.");
			continue;
		}
		const inventoryComplete = complete(source);
		if (!inventoryComplete)
			warn("ambiguous_binding", "Couldn’t list every export for a public entry point.");
		entities.push({
			id: key("ts-module:" + pkg + ":" + encodeURIComponent(subpath)),
			kind: "module",
			label: subpath,
			package: pkg,
			subpath,
			source: { path: relative(file) },
			inventory_complete: inventoryComplete,
		});
		for (const exported of checker.getExportsOfModule(module)) {
			const label = exported.getName();
			if (entities.length >= 250000) fail("limit");
			const symbol = resolve(exported);
			const nodes =
				symbol?.declarations?.filter((decl) => {
					const file = decl.getSourceFile().fileName;
					return local(decl) || (file.startsWith(root) && paths.has(relative(file)));
				}) || [];
			const binding = exported.declarations?.find(local);
			const base =
				"ts-api:" +
				pkg +
				":" +
				encodeURIComponent(subpath) +
				":" +
				encodeURIComponent(label);
			if (!nodes.length) {
				entities.push({
					id: key(base),
					label,
					kind: "export",
					package: pkg,
					subpath,
					declaration: "unresolved",
					source: binding ? position(binding) : { path: relative(file) },
				});
				warn("unresolved_reference", "A public export has no resolved declaration.");
				continue;
			}
			const groups = new Map();
			for (const decl of nodes) {
				const declKind = kind(decl);
				if (!groups.has(declKind)) groups.set(declKind, []);
				groups.get(declKind).push(decl);
			}
			const specs = [];
			for (const declKind of ["class", "function", "interface", "alias"]) {
				const group = groups.get(declKind);
				if (group) specs.push({ declaration: declKind, decls: group, node: group[0] });
			}
			const valueNodes = (groups.get("other") || []).filter(
				(decl) => !ts.isModuleDeclaration(decl) && !ts.isEnumDeclaration(decl),
			);
			if (valueNodes.length) {
				const valueNode = valueNodes[0];
				const valueType = checker.getTypeOfSymbolAtLocation(symbol, valueNode);
				if (valueType.flags & (ts.TypeFlags.Any | ts.TypeFlags.Unknown)) {
					specs.push({
						declaration: "unresolved",
						decls: valueNodes,
						node: valueNode,
					});
					warn("unresolved_reference", "Couldn’t tell the type of a public export.");
				} else {
					const callSignatures = valueType.getCallSignatures();
					const constructSignatures = valueType.getConstructSignatures();
					if (!groups.has("function") && callSignatures.length) {
						specs.push({
							declaration: "function",
							decls: valueNodes,
							node: valueNode,
							callSignatures,
						});
					}
					if (!groups.has("class") && constructSignatures.length) {
						specs.push({
							declaration: "class",
							decls: valueNodes,
							node: valueNode,
							constructSignatures,
						});
					}
				}
			}
			if (!specs.length) {
				const other = groups.get("other") || nodes;
				specs.push({ declaration: "other", decls: other, node: other[0] });
			}
			const created = [];
			for (const spec of specs) {
				if (entities.length >= 250000) fail("limit");
				const origin = local(spec.node) ? spec.node : binding;
				const row = {
					id: key(specs.length > 1 ? base + "#" + spec.declaration : base),
					label,
					kind: ["interface", "alias"].includes(spec.declaration) ? "type" : "export",
					package: pkg,
					subpath,
					declaration: spec.declaration,
					source: origin ? position(origin) : { path: relative(file) },
				};
				entities.push(row);
				created.push({ row, spec });
				pending.push({ row, spec, symbol });
			}
			const typeTarget =
				["interface", "alias"]
					.map((k) => created.find((c) => c.spec.declaration === k)?.row)
					.find(Boolean) ||
				created.find(
					(c) =>
						(c.spec.declaration === "class" && !c.spec.constructSignatures) ||
						(c.spec.declaration === "other" &&
							c.spec.decls.some((d) => ts.isEnumDeclaration(d))),
				)?.row;
			const valueTarget = ["class", "function", "other", "unresolved"]
				.map((k) => created.find((c) => c.spec.declaration === k)?.row)
				.find(Boolean);
			if (typeTarget) {
				if (!ids.type.has(symbol)) ids.type.set(symbol, []);
				ids.type.get(symbol).push(typeTarget);
			}
			if (valueTarget) {
				if (!ids.value.has(symbol)) ids.value.set(symbol, []);
				ids.value.get(symbol).push(valueTarget);
			}
		}
	}
	for (const { row, spec, symbol } of pending) {
		const { decls, node } = spec;
		function reference(target, relation, from, space = "type") {
			const choices = ids[space].get(resolve(target)) || [];
			const local = choices.filter((e) => e.subpath === row.subpath);
			const matches = local.length ? local : choices;
			if (matches.length === 1) {
				const endpoint = matches[0];
				if (
					relation !== "references" &&
					!["class", "interface", "alias"].includes(endpoint.declaration)
				) {
					warn("incomplete_links", "A public type has no compatible type declaration.");
					return;
				}
				link(relation, from.id, endpoint.id);
			} else if (matches.length > 1)
				warn("ambiguous_binding", "A public type has several export names.");
		}
		function visit(expr, relation, from) {
			if (!expr) return;
			if (ts.isTypeReferenceNode(expr) || ts.isExpressionWithTypeArguments(expr)) {
				reference(
					checker.getSymbolAtLocation(expr.typeName || expr.expression),
					relation,
					from,
					"type",
				);
			}
			ts.forEachChild(expr, (child) => visit(child, relation, from));
		}
		function inferred(type, relation, from) {
			const pendingTypes = [type];
			const visited = new Set();
			while (pendingTypes.length) {
				const current = pendingTypes.pop();
				if (visited.has(current)) continue;
				if (visited.size >= 4096) {
					warn("incomplete_links", "An inferred type exceeds the traversal limit.");
					return;
				}
				visited.add(current);
				if (
					current.flags &
					(ts.TypeFlags.Any |
						ts.TypeFlags.Unknown |
						ts.TypeFlags.Conditional |
						ts.TypeFlags.IndexedAccess)
				) {
					warn("incomplete_links", "An inferred public type could not be resolved.");
					continue;
				}
				const space =
					!current.aliasSymbol &&
					current.flags & ts.TypeFlags.Object &&
					current.objectFlags & ts.ObjectFlags.Anonymous
						? "value"
						: "type";
				reference(current.aliasSymbol || current.symbol, relation, from, space);
				if (current.aliasTypeArguments) {
					for (const arg of current.aliasTypeArguments) pendingTypes.push(arg);
				}
				if (current.isUnionOrIntersection()) {
					for (const part of current.types) pendingTypes.push(part);
				} else if (
					current.flags & ts.TypeFlags.Object &&
					current.objectFlags & ts.ObjectFlags.Reference
				) {
					for (const arg of checker.getTypeArguments(current)) pendingTypes.push(arg);
				}
			}
		}
		function callable(target, signatures, sourceNodes = []) {
			target.signature_status = signatures.length ? "complete" : "unknown";
			target.signatures = signatures.map((sig) => {
				const result = { parameters: [] };
				for (const parameter of sig.getParameters()) {
					const decl = parameter.valueDeclaration || parameter.declarations?.[0];
					if (!decl?.name) {
						target.signature_status = "partial";
						continue;
					}
					const type = checker.getTypeOfSymbolAtLocation(parameter, decl);
					const binding =
						ts.isObjectBindingPattern(decl.name) || ts.isArrayBindingPattern(decl.name);
					if (binding && type.flags & (ts.TypeFlags.Any | ts.TypeFlags.Unknown))
						target.signature_status = "partial";
					result.parameters.push({
						name: binding ? key(bindingName(decl.name)) : parameter.name,
						optional: !!(decl.questionToken || decl.initializer || decl.dotDotDotToken),
						variadic: !!decl.dotDotDotToken,
						passing: "positional_only",
						type: typeText(type, decl.type),
					});
					visit(decl.type, "accepts", target);
					if (!decl.type) inferred(type, "accepts", target);
				}
				if (target.declaration !== "constructor") {
					const type = sig.getReturnType();
					result.returns = typeText(
						type,
						sig.declaration?.type,
						checker.getTypePredicateOfSignature(sig),
					);
					if (sig.declaration?.type) visit(sig.declaration.type, "returns", target);
					else inferred(type, "returns", target);
				}
				return result;
			});
			if (
				target.signature_status === "complete" &&
				(hasSyntaxError(sourceNodes) ||
					hasSyntaxError(signatures.map((sig) => sig.declaration)))
			)
				target.signature_status = "partial";
			if (target.signature_status !== "complete")
				warn("incomplete_signature", "A public callable has an incomplete signature.");
			target.signature = (
				target.label +
				"(" +
				(target.signatures[0]?.parameters || [])
					.map((p) => p.name + (p.optional ? "?" : "") + ": " + p.type)
					.join(", ") +
				")"
			).slice(0, 512);
		}
		if (row.declaration === "unresolved") continue;
		if (row.declaration === "function")
			callable(
				row,
				spec.callSignatures ||
					checker.getTypeOfSymbolAtLocation(symbol, node).getCallSignatures(),
				decls,
			);
		else if (row.declaration === "alias") {
			row.signature =
				"type " +
				row.label +
				" = " +
				typeText(checker.getTypeFromTypeNode(node.type), node.type);
			visit(node.type, "references", row);
		} else if (row.declaration === "other") {
			const type = checker.getTypeOfSymbolAtLocation(symbol, node);
			if (node.type) visit(node.type, "references", row);
			else inferred(type, "references", row);
		} else row.signature = row.declaration + " " + row.label;
		if (row.declaration === "class" && spec.constructSignatures?.length) {
			if (node.type) visit(node.type, "references", row);
			else inferred(checker.getTypeOfSymbolAtLocation(symbol, node), "references", row);
			const ctorDecl = spec.constructSignatures[0].declaration;
			const id = key(row.id + ":constructor");
			const target = {
				id,
				kind: "member",
				label: "constructor",
				source:
					ctorDecl && ctorDecl.pos >= 0 && ctorDecl.getSourceFile() && local(ctorDecl)
						? position(ctorDecl)
						: row.source,
				declaration: "constructor",
				static: false,
			};
			entities.push(target);
			link("contains", row.id, id);
			callable(target, spec.constructSignatures, decls);
		}
		const seen = new Set();
		function member(item) {
			const flags = ts.getCombinedModifierFlags(item);
			if (
				flags & (ts.ModifierFlags.Private | ts.ModifierFlags.Protected) ||
				(item.name && ts.isPrivateIdentifier(item.name))
			)
				return;
			const ctor = ts.isConstructorDeclaration(item);
			const method = ts.isMethodDeclaration(item) || ts.isMethodSignature(item);
			if (!ctor && (!item.name || ts.isComputedPropertyName(item.name))) {
				warn("unsupported_syntax", "A public member has no literal name.");
				return;
			}
			const label = ctor ? "constructor" : item.name.text;
			const isStatic = !!(flags & ts.ModifierFlags.Static);
			const id = key(
				row.id +
					":" +
					(ctor
						? "constructor"
						: (isStatic ? "static:" : "instance:") + encodeURIComponent(label)),
			);
			if (seen.has(id)) return;
			seen.add(id);
			const target = {
				id,
				kind: "member",
				label,
				source: local(item) ? position(item) : row.source,
				declaration: ctor ? "constructor" : method ? "method" : "property",
				static: isStatic,
			};
			entities.push(target);
			link("contains", row.id, id);
			if (ctor) {
				callable(
					target,
					checker.getTypeOfSymbolAtLocation(symbol, node).getConstructSignatures(),
					[item, ...decls],
				);
			} else {
				const type = checker.getTypeAtLocation(item.name);
				if (method)
					callable(target, checker.getNonNullableType(type).getCallSignatures(), [
						item,
						...decls,
					]);
				else {
					target.signature = (label + ": " + typeText(type, item.type)).slice(0, 512);
					visit(item.type, "references", target);
					if (!item.type) inferred(type, "references", target);
				}
			}
		}
		for (const decl of decls) {
			if (
				(row.declaration === "class" && !ts.isClassDeclaration(decl)) ||
				(row.declaration === "interface" && !ts.isInterfaceDeclaration(decl)) ||
				!["class", "interface"].includes(row.declaration)
			)
				continue;
			for (const heritage of decl.heritageClauses || [])
				for (const base of heritage.types) {
					reference(
						checker.getSymbolAtLocation(base.expression),
						heritage.token === ts.SyntaxKind.ImplementsKeyword
							? "implements"
							: "extends",
						row,
						row.declaration === "class" &&
							heritage.token === ts.SyntaxKind.ExtendsKeyword
							? "value"
							: "type",
					);
					for (const arg of base.typeArguments || []) visit(arg, "references", row);
				}
			for (const item of decl.members) {
				if (ts.isConstructorDeclaration(item)) {
					if (row.declaration !== "class") continue;
					for (const param of item.parameters)
						if (ts.isParameterPropertyDeclaration(param, item)) member(param);
				}
				if (!ts.isClassStaticBlockDeclaration(item)) member(item);
			}
		}
	}
}
try {
	if (Number(process.versions.node.split(".")[0]) < 22) fail("setup");
	const ts = require(compiler);
	if (ts.version !== version) fail("setup");
	project(ts);
	process.stdout.write(
		JSON.stringify({ entities, relationships, diagnostics, omitted, configs: [...configs] }),
	);
} catch (error) {
	process.stdout.write(
		JSON.stringify({
			error: ["config", "setup"].includes(error.message) ? error.message : "compiler",
		}),
	);
}
