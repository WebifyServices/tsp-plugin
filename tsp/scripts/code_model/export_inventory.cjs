"use strict";

const CONFLICT_CODES = new Set([2300, 2308, 2309, 2323, 2393, 2395, 2434, 2451, 2484, 2498, 2528]);

module.exports = function exportInventory(ts, program, checker, errors, blockedLinks = false) {
	const syntactic = new Set(program.getSyntacticDiagnostics().map((error) => error.file));
	const invalid = new Set(syntactic);
	for (const error of errors)
		if (!error.file || CONFLICT_CODES.has(error.code)) invalid.add(error.file);
	const resolve = (symbol) =>
		symbol && symbol.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(symbol) : symbol;
	function complete(entry) {
		if (blockedLinks) return false;
		const pending = [entry];
		const seen = new Set();
		const syntaxPending = [];
		while (pending.length) {
			const file = pending.pop();
			if (seen.has(file)) continue;
			if (invalid.has(undefined) || invalid.has(file) || seen.size >= 20000) return false;
			seen.add(file);
			const mod = checker.getSymbolAtLocation(file);
			const explicit = new Set();
			if (mod?.exports) {
				for (const name of mod.exports.keys()) {
					if (
						name !== ts.InternalSymbolName.ExportStar &&
						name !== ts.InternalSymbolName.Default &&
						name !== ts.InternalSymbolName.ExportEquals
					)
						explicit.add(name);
				}
			}
			const starSeen = new Map();
			for (const stmt of file.statements) {
				if (ts.isExportAssignment(stmt) && stmt.isExportEquals) return false;
				if (!ts.isExportDeclaration(stmt) || !stmt.moduleSpecifier) continue;
				const target = checker.getSymbolAtLocation(stmt.moduleSpecifier);
				const sources = target?.declarations?.filter(ts.isSourceFile);
				if (stmt.exportClause) {
					if (sources?.length) syntaxPending.push(...sources);
					continue;
				}
				if (!sources?.length) return false;
				for (const exp of checker.getExportsOfModule(target)) {
					const name = exp.escapedName;
					if (
						name === ts.InternalSymbolName.Default ||
						name === ts.InternalSymbolName.ExportEquals ||
						explicit.has(name)
					)
						continue;
					const resolved = resolve(exp);
					if (starSeen.has(name)) {
						const prev = starSeen.get(name);
						const same =
							prev.raw === exp ||
							(resolved?.declarations?.length && prev.target === resolved);
						if (!same) return false;
					} else {
						starSeen.set(name, { raw: exp, target: resolved });
					}
				}
				pending.push(...sources);
			}
		}
		const entryMod = checker.getSymbolAtLocation(entry);
		if (entryMod) {
			for (const exp of checker.getExportsOfModule(entryMod)) {
				const resolved = resolve(exp);
				for (const decl of resolved?.declarations || []) {
					if (syntactic.has(decl.getSourceFile())) return false;
				}
			}
		}
		const syntaxSeen = new Set();
		while (syntaxPending.length) {
			const file = syntaxPending.pop();
			if (syntaxSeen.has(file)) continue;
			if (syntactic.has(undefined) || syntactic.has(file) || syntaxSeen.size >= 20000)
				return false;
			syntaxSeen.add(file);
			for (const stmt of file.statements) {
				if (!ts.isExportDeclaration(stmt) || !stmt.moduleSpecifier) continue;
				const target = checker.getSymbolAtLocation(stmt.moduleSpecifier);
				const sources = target?.declarations?.filter(ts.isSourceFile);
				if (sources?.length) syntaxPending.push(...sources);
			}
		}
		return true;
	}
	return { complete, syntactic };
};
