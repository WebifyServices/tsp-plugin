"use strict";
const path = require("node:path").posix;

function directory(base, target) {
	if (!target || /^(?:\/|[A-Za-z]:)/.test(target) || target.includes("\\")) return;
	const folder = path.join(base, target);
	if (folder === ".." || folder.startsWith("../") || folder.split("/").includes("node_modules"))
		return;
	return folder;
}

function emitWorkspace(ts, snapshot, compilerHost, folder, declarations) {
	const config = folder + "/tsconfig.json";
	if (!snapshot.fileExists(config)) return;
	const parsed = ts.getParsedCommandLineOfConfigFile(config, {}, snapshot);
	if (
		!parsed ||
		parsed.errors.length ||
		parsed.options.outFile ||
		parsed.projectReferences?.length
	)
		return;
	const output = parsed.options.declarationDir || parsed.options.outDir;
	if (!output?.startsWith(folder + "/")) return;
	const options = {
		...parsed.options,
		declaration: true,
		emitDeclarationOnly: true,
		noEmit: false,
		plugins: [],
		types: parsed.options.types || [],
	};
	const program = ts.createProgram(parsed.fileNames, options, compilerHost);
	if (ts.getPreEmitDiagnostics(program).some((d) => d.category === ts.DiagnosticCategory.Error))
		return;
	const emitted = new Map();
	const result = program.emit(
		undefined,
		(file, text, bom, errors, sources) => {
			if (!file.startsWith(output + "/") || !/\.d\.[cm]?ts$/.test(file)) return;
			const source = sources?.[0]?.fileName;
			if (
				sources?.length !== 1 ||
				!source?.startsWith(folder + "/") ||
				!snapshot.fileExists(source) ||
				snapshot.fileExists(file) ||
				emitted.has(file)
			)
				throw new Error("ambiguous workspace output");
			emitted.set(file, { text, source });
		},
		undefined,
		true,
	);
	if (!result.emitSkipped && !result.diagnostics.length)
		for (const [file, value] of emitted) declarations.set(file, value);
}

module.exports = function workspaces(
	ts,
	input,
	root,
	host,
	compilerHost,
	declarations,
	{ reject, owner },
	read,
) {
	const { lock, files } = input;
	if (!lock) return;
	const links = new Map(
		Object.entries(lock.workspaces).map(([location, target]) => [
			path.join(root, lock.directory, location),
			target,
		]),
	);
	const registry = Object.keys(
		lock.manager === "npm"
			? lock.packages
			: lock.manager === "pnpm"
				? lock.resolutions
				: lock.specifiers,
	);
	for (const location of registry)
		links.set(path.join(root, lock.directory, location), undefined);
	const caches = new Map();
	function resolutionCache(file, options) {
		if (!caches.has(options)) caches.set(options, new Map());
		const cache = caches.get(options);
		const directory = owner(file.slice(root.length))?.folder ?? path.dirname(file);
		if (!cache.has(directory))
			cache.set(
				directory,
				ts.createModuleResolutionCache(host.getCurrentDirectory(), (file) => file, options),
			);
		return cache.get(directory);
	}
	const builds = new Set();
	const snapshot = {
		...host,
		fileExists: (file) =>
			file.startsWith(root) && Object.hasOwn(files, file.slice(root.length)),
		readFile: (file) => (snapshot.fileExists(file) ? host.readFile(file) : undefined),
	};
	function lookup(file, name) {
		for (
			let dir = path.dirname(file);
			dir.startsWith(root) || dir === host.getCurrentDirectory();
			dir = path.dirname(dir)
		) {
			const location = path.join(dir, "node_modules", name);
			if (links.has(location)) return links.get(location);
		}
	}
	function byName(name) {
		const matches = lock.importers.filter((importer) => {
			const folder = directory(lock.directory, importer);
			const json = folder && files[path.join(folder, "package.json")];
			if (!json) return false;
			try {
				return JSON.parse(json)?.name === name;
			} catch {
				return false;
			}
		});
		return matches.length === 1 ? matches[0] : undefined;
	}
	function resolve(name, specifier, target, mode, options) {
		if (target === null) {
			target = byName(name);
			if (!target) return reject(name, "no unique workspace importer in the snapshot");
		}
		const dir = directory(lock.directory, target);
		if (!dir) return reject(name, "workspace path outside the repository or in node_modules");
		const folder = path.join(root, dir);
		host.includeWorkspace(folder);
		const manifest = snapshot.readFile(folder + "/package.json");
		if (!manifest) return reject(name, "workspace package.json missing from the snapshot");
		const pkg = JSON.parse(manifest);
		if (pkg?.name !== name) return reject(name, "workspace package name differs");
		const types = pkg.types || pkg.typings;
		if (specifier === name && pkg.exports === undefined && typeof types === "string") {
			pkg.exports = types.startsWith("./") ? types : "./" + types;
		}
		const prefix = "/node_modules/" + name + "/";
		const metadata = prefix + "package.json";
		function declaration(file) {
			if (!file.startsWith(prefix) || !/\.[cm]?tsx?$/.test(file)) return;
			const source = path.join(folder, file.slice(prefix.length));
			if (!source.startsWith(folder + "/")) return;
			if (snapshot.fileExists(source)) return source;
			if (!/\.d\.[cm]?ts$/.test(source)) return;
			if (!builds.has(folder)) {
				builds.add(folder);
				emitWorkspace(ts, snapshot, compilerHost, folder, declarations);
			}
			if (declarations.has(source)) return source;
		}
		const { resolvedModule } = ts.resolveModuleName(
			specifier,
			"/entry.ts",
			options,
			{
				fileExists: (file) => file === metadata || declaration(file) !== undefined,
				readFile: (file) => (file === metadata ? JSON.stringify(pkg) : undefined),
			},
			undefined,
			undefined,
			mode,
		);
		const source = resolvedModule && declaration(resolvedModule.resolvedFileName);
		if (!source)
			return reject(
				name,
				"workspace types missing from the snapshot and no unambiguous tsconfig mapping",
			);
		return {
			resolvedFileName: source,
			extension: source.match(/(?:\.d)?\.[cm]?tsx?$/)[0],
			isExternalLibraryImport: true,
		};
	}
	function resolutionHost(file) {
		const issuer = file.slice(root.length);
		return {
			...compilerHost,
			readFile: (path) => read(path, issuer),
			fileExists: (path) => read(path, issuer) !== undefined,
		};
	}
	function defaultTypeReferenceMode(source, opts) {
		if (!source) return undefined;
		if (typeof ts.getDefaultResolutionModeForFileWorker === "function")
			return ts.getDefaultResolutionModeForFileWorker(source, opts);
		const resolution = ts.getEmitModuleResolutionKind
			? ts.getEmitModuleResolutionKind(opts)
			: opts.moduleResolution;
		const usesExports =
			(resolution >= ts.ModuleResolutionKind.Node16 &&
				resolution <= ts.ModuleResolutionKind.NodeNext) ||
			opts.resolvePackageJsonExports === true ||
			opts.resolvePackageJsonImports === true ||
			(resolution === ts.ModuleResolutionKind.Bundler &&
				opts.resolvePackageJsonExports !== false);
		return usesExports ? source.impliedNodeFormat : undefined;
	}
	compilerHost.resolveTypeReferenceDirectiveReferences = (
		directives,
		file,
		reference,
		opts,
		source,
	) =>
		directives.map((directive) =>
			ts.resolveTypeReferenceDirective(
				typeof directive === "string" ? directive : directive.fileName,
				file,
				opts,
				resolutionHost(file),
				reference,
				undefined,
				ts.getModeForFileReference(directive, defaultTypeReferenceMode(source, opts)),
			),
		);
	compilerHost.resolveModuleNameLiterals = (literals, file, reference, opts, source) =>
		literals.map((literal) => {
			const specifier = literal.text;
			const mode = ts.getModeForUsageLocation?.(source, literal, opts);
			const name = /^(?:@[\w.-]+\/)?[\w-][\w.-]*(?=\/|$)/.exec(specifier)?.[0];
			const target = name && lookup(file, name);
			if (target === undefined)
				return ts.resolveModuleName(
					specifier,
					file,
					opts,
					resolutionHost(file),
					resolutionCache(file, opts),
					reference,
					mode,
				);
			try {
				if (opts.paths || opts.baseUrl) {
					const mapped = ts.resolveModuleName(
						specifier,
						file,
						opts,
						snapshot,
						undefined,
						reference,
						mode,
					);
					if (mapped.resolvedModule) return mapped;
				}
				return { resolvedModule: resolve(name, specifier, target, mode, opts) };
			} catch {
				reject(name, "invalid workspace manifest or tsconfig");
				return { resolvedModule: undefined };
			}
		});
};
