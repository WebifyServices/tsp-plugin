"use strict";
const fs = require("node:fs");
const path = require("node:path");

module.exports = function dependencies({ lock, files, config }, warn) {
	const base = path.resolve(lock?.directory || ".");
	const packages = new Map();
	const manifests = new Map();
	const verified = new Map();
	const stores = new Map();
	const cache = new Map();
	const reported = new Set();
	const paths = new Map();
	let bytes = 0;
	let npm;

	function reject(name, reason) {
		if (!reported.has(name)) {
			reported.add(name);
			warn("unresolved_reference", "Cannot verify " + name + ": " + reason + ".");
		}
	}

	function read(file) {
		const info = fs.statSync(file);
		if (!info.isFile() || fs.realpathSync(file) !== file) throw new Error();
		bytes += info.size;
		if (bytes > 64 * 1024 * 1024 || cache.size >= 10000) throw new Error();
		return fs.readFileSync(file, "utf8");
	}

	function owner(issuer) {
		let dir = path.dirname(issuer || config);
		for (;;) {
			const folder = path.resolve(dir);
			if (verified.has(folder)) return verified.get(folder);
			const file = path.posix.join(dir, "package.json");
			if (Object.hasOwn(files, file)) {
				if (!manifests.has(file))
					manifests.set(file, { folder, manifest: JSON.parse(files[file]) });
				return manifests.get(file);
			}
			if (dir === "." || dir === path.dirname(dir)) return;
			dir = path.dirname(dir);
		}
	}

	function declaredRange(manifest, name) {
		return (
			manifest.optionalDependencies?.[name] ??
			manifest.dependencies?.[name] ??
			manifest.devDependencies?.[name] ??
			manifest.peerDependencies?.[name]
		);
	}

	function selection(name, issuer, modules) {
		const source = (!issuer && stores.get(modules)) || owner(issuer);
		if (!source) return;
		const { folder, manifest, locator } = source;
		const location = path.posix.join(
			path.relative(base, folder).split(path.sep).join("/"),
			"node_modules",
			name,
		);
		const declared = declaredRange(manifest, name);
		const selector = locator ? lock.snapshots[locator]?.[name] : lock.specifiers[location];
		if (lock.manager === "yarn") {
			const spec = declared ?? selector;
			if (typeof spec !== "string") return;
			const normalized = spec.startsWith("npm:") ? spec : "npm:" + spec;
			if (selector && selector !== spec && selector !== normalized) return null;
			return (
				lock.resolutions[name + "@" + spec] ??
				lock.resolutions[name + "@" + normalized] ??
				null
			);
		}
		let version = locator ? selector : lock.resolutions[location];
		if (!locator && selector && declared && selector !== declared) return null;
		if (!version) {
			if (!locator && declared) return null;
			const physical = path
				.relative(base, path.join(modules, name))
				.split(path.sep)
				.join("/");
			version = lock.resolutions[physical];
			if (!version) return;
			const parent = owner(
				path.relative(process.cwd(), path.join(modules, "..", "package.json")),
			);
			const range = parent && declaredRange(parent.manifest, name);
			if (range && lock.specifiers[physical] && range !== lock.specifiers[physical])
				return null;
		}
		const ref = version.replace(/^\//, "");
		return ref.split("(")[0].includes("@") ? ref : name + "@" + ref;
	}

	function verify(folder, name, locator) {
		const location = path.relative(base, folder).split(path.sep).join("/");
		if (lock?.problem) return reject(name, lock.problem);
		const isNpm = lock?.manager === "npm";
		const pin = locator?.split("(")[0];
		const expected = isNpm
			? (lock.names[location] ?? name)
			: pin?.slice(0, pin.lastIndexOf("@"));
		const id = isNpm ? location : expected;
		if (!lock || !id || location.startsWith("../") || !Object.hasOwn(lock.packages, id))
			return reject(name, "no lockfile entry with a pinned version");
		const versions = lock.packages[id];
		const version = isNpm
			? Object.keys(versions)[0]
			: pin.slice(pin.lastIndexOf("@") + 1).split("_")[0];
		if (!Object.hasOwn(versions, version))
			return reject(name, "no lockfile entry with a pinned version");
		const real = fs.realpathSync(folder);
		if (
			real !== folder &&
			!(
				lock.manager === "pnpm" &&
				real.startsWith(path.join(base, "node_modules", ".pnpm") + path.sep) &&
				real.endsWith(path.sep + path.join("node_modules", expected))
			)
		)
			return reject(name, "unexpected package link");
		const metadata = read(path.join(real, "package.json"));
		const manifest = JSON.parse(metadata);
		if (manifest.version !== version)
			return reject(name, "installed version differs from the lockfile");
		if (manifest.name !== expected) return reject(name, "package name differs");
		const integrity = versions[manifest.version];
		if (lock.manager === "npm") {
			npm ??= JSON.parse(
				read(path.join(base, "node_modules", ".package-lock.json")),
			).packages;
			const installed = npm?.[location];
			if (installed?.version !== manifest.version)
				return reject(name, "installed version differs from the lockfile");
			if (!integrity || integrity !== installed.integrity)
				return reject(name, "integrity differs from the lockfile");
		}
		if (
			lock.manager === "pnpm" &&
			lock.installed &&
			integrity &&
			lock.installed[id]?.[manifest.version] !== integrity
		)
			return reject(name, "integrity differs from the installed lockfile");
		const pkg = { real, metadata, folder: real, locator, manifest };
		verified.set(real, pkg);
		if (lock.manager === "pnpm" && real !== folder)
			stores.set(real.slice(0, -expected.length - 1), pkg);
		return pkg;
	}

	function installed(file, issuer) {
		if (!issuer && cache.has(file)) return cache.get(file);
		const match =
			/^((?:.*\/)?node_modules\/)((?:@[\w.-]+\/)?[\w.-]+)\/((?:[\w.-]+\/)*(?:package\.json|[\w.-]+\.d\.[cm]?ts))$/.exec(
				file,
			);
		if (!match) return;
		const [, prefix, name, suffix] = match;
		if (name.startsWith(".")) return;
		const folder = path.resolve(prefix, name);
		try {
			if (!fs.existsSync(folder)) return;
			const known = verified.get(folder);
			const locator =
				lock && lock.manager !== "npm" && (!known || (issuer && owner(issuer) !== known))
					? selection(name, issuer, path.resolve(prefix))
					: known?.locator;
			if (locator === undefined && lock && !lock.problem && lock.manager !== "npm") return;
			const key = JSON.stringify([folder, locator]);
			if (!packages.has(key)) {
				packages.set(key, undefined);
				packages.set(key, verify(folder, name, locator));
			}
			const pkg = packages.get(key);
			if (!pkg) return;
			if (cache.has(file)) return cache.get(file);
			const { real, metadata } = pkg;
			const target = path.join(real, suffix);
			if (!fs.existsSync(target)) return;
			cache.set(file, suffix === "package.json" ? metadata : read(target));
			paths.set(file, path.relative(process.cwd(), target).split(path.sep).join("/"));
			return cache.get(file);
		} catch {
			return reject(name, "could not read verified package files");
		}
	}

	function missing(specifier) {
		const name = /^(?:@[\w.-]+\/)?[\w.-]+/.exec(specifier)?.[0];
		if (!name || name.startsWith(".")) return;
		reject(name, "not installed or missing type declarations");
	}
	return { installed, missing, paths, reject, owner };
};
