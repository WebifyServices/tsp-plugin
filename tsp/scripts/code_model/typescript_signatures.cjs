"use strict";

module.exports = function signatures(ts, checker, bound) {
	function bindingName(name) {
		if (ts.isIdentifier(name)) return name.text;
		const parts = name.elements.map((element) => {
			if (ts.isOmittedExpression(element)) return "";
			const property = element.propertyName;
			let prefix = "";
			if (property) {
				if (ts.isComputedPropertyName(property)) prefix = "[...]: ";
				else if (ts.isStringLiteral(property))
					prefix = JSON.stringify(property.text) + ": ";
				else prefix = property.text + ": ";
			}
			const rest = element.dotDotDotToken ? "..." : "";
			return (
				rest + prefix + bindingName(element.name) + (element.initializer ? " = ..." : "")
			);
		});
		if (ts.isObjectBindingPattern(name))
			return parts.length ? "{ " + parts.join(", ") + " }" : "{}";
		return "[" + parts.join(", ") + (parts.at(-1) === "" ? "," : "") + "]";
	}

	const flags =
		ts.NodeBuilderFlags.NoTruncation |
		ts.NodeBuilderFlags.UseStructuralFallback |
		ts.NodeBuilderFlags.UseAliasDefinedOutsideCurrentScope;

	function needsDeclaredShape(node) {
		return (
			(ts.isTypeLiteralNode(node) &&
				node.members.length === 1 &&
				(ts.isCallSignatureDeclaration(node.members[0]) ||
					ts.isConstructSignatureDeclaration(node.members[0]))) ||
			ts.isGetAccessorDeclaration(node) ||
			ts.isSetAccessorDeclaration(node) ||
			ts.forEachChild(node, needsDeclaredShape)
		);
	}

	function needsResolution(node) {
		return (
			ts.isTypeQueryNode(node) ||
			(ts.isImportTypeNode(node) && node.isTypeOf) ||
			(ts.isTypeReferenceNode(node) &&
				checker.getTypeFromTypeNode(node).flags & ts.TypeFlags.TypeParameter) ||
			ts.forEachChild(node, needsResolution)
		);
	}

	function typeNode(type, annotation) {
		const base = type.isLiteral() ? checker.getBaseTypeOfLiteralType(type) : type;
		const same = annotation && checker.getTypeFromTypeNode(annotation) === base;
		const aliasBody = same && base.aliasSymbol?.declarations?.includes(annotation.parent);
		const resolved = checker.typeToTypeNode(
			base,
			same ? annotation : undefined,
			aliasBody ? flags | ts.NodeBuilderFlags.InTypeAlias : flags,
		);
		return same && needsDeclaredShape(annotation) && !needsResolution(annotation)
			? annotation
			: resolved;
	}

	/** A write position asks the checker for the setter's input instead of the read type. */
	function writePosition() {
		const source = ts.createSourceFile(
			"write.ts",
			"target[0] = value",
			ts.ScriptTarget.Latest,
			true,
		);
		return source.statements[0].expression.left.argumentExpression;
	}

	let write;

	/** The compiler can emit accessor declarations with their original generic signatures. */
	function accessorTypes(type, node) {
		const replacements = new Map();
		if (!node || !ts.isTypeLiteralNode(node)) return replacements;
		for (const part of node.members) {
			const setter = ts.isSetAccessorDeclaration(part);
			if (!setter && !ts.isGetAccessorDeclaration(part)) continue;
			const target = setter ? part.parameters[0]?.type : part.type;
			if (!target || ts.isComputedPropertyName(part.name)) continue;
			const symbol = type.getProperty(part.name.text);
			if (!symbol?.valueDeclaration) continue;
			const resolved = checker.getTypeOfSymbolAtLocation(
				symbol,
				setter ? (write ??= writePosition()) : symbol.valueDeclaration,
			);
			replacements.set(target, typeNode(resolved));
		}
		return replacements;
	}

	function typeText(type, annotation, predicate) {
		const target = predicate ? predicate.type : type;
		const node = target && typeNode(target, predicate ? annotation?.type : annotation);
		const accessors = accessorTypes(target, node);
		let remaining = 512;

		function modifiers(part) {
			return (part.modifiers || [])
				.map((m) => ts.tokenToString(m.kind))
				.filter(Boolean)
				.map((word) => word + " ")
				.join("");
		}
		function nameOf(name) {
			if (ts.isStringLiteral(name)) return JSON.stringify(name.text);
			if (ts.isNumericLiteral(name)) return name.text;
			if (ts.isComputedPropertyName(name)) return "[" + describe(name.expression) + "]";
			if (ts.isObjectBindingPattern(name) || ts.isArrayBindingPattern(name))
				return bindingName(name);
			return describe(name);
		}
		function field(part) {
			return (
				modifiers(part) +
				(part.dotDotDotToken ? "..." : "") +
				nameOf(part.name) +
				(part.questionToken ? "?" : "") +
				": " +
				describe(part.type)
			);
		}
		function generics(args) {
			return args?.length ? "<" + args.map(describe).join(", ") + ">" : "";
		}
		function signature(part, arrow = false) {
			const parameters = part.parameters.map(field).join(", ");
			const result = part.type ? (arrow ? " => " : ": ") + describe(part.type) : "";
			return generics(part.typeParameters) + "(" + parameters + ")" + result;
		}
		function member(part) {
			if (ts.isPropertySignature(part)) return field(part);
			if (ts.isIndexSignatureDeclaration(part))
				return (
					modifiers(part) +
					"[" +
					part.parameters.map(field).join(", ") +
					"]: " +
					describe(part.type)
				);
			if (ts.isCallSignatureDeclaration(part)) return signature(part);
			if (ts.isConstructSignatureDeclaration(part)) return "new " + signature(part);
			const name = nameOf(part.name);
			if (ts.isGetAccessorDeclaration(part)) return "get " + name + signature(part);
			if (ts.isSetAccessorDeclaration(part)) return "set " + name + signature(part);
			return name + (part.questionToken ? "?" : "") + signature(part);
		}
		function mappedModifier(token, marker) {
			if (!token) return "";
			const sign =
				token.kind === ts.SyntaxKind.MinusToken || token.kind === ts.SyntaxKind.PlusToken;
			return (sign ? ts.tokenToString(token.kind) : "") + marker;
		}
		function mappedType(part) {
			const key = part.typeParameter;
			const rename = part.nameType ? " as " + describe(part.nameType) : "";
			return (
				"{ " +
				mappedModifier(part.readonlyToken, "readonly ") +
				"[" +
				describe(key.name) +
				" in " +
				describe(key.constraint) +
				rename +
				"]" +
				mappedModifier(part.questionToken, "?") +
				": " +
				describe(part.type) +
				"; }"
			);
		}
		function describe(input) {
			const part = accessors.get(input) ?? input;
			if (!part || --remaining < 0) return "...";
			if (ts.isIdentifier(part)) return part.text;
			if (ts.isQualifiedName(part)) return describe(part.left) + "." + describe(part.right);
			if (ts.isPropertyAccessExpression(part))
				return describe(part.expression) + "." + describe(part.name);
			if (ts.isTypeReferenceNode(part))
				return describe(part.typeName) + generics(part.typeArguments);
			if (ts.isTypeParameterDeclaration(part))
				return (
					modifiers(part) +
					describe(part.name) +
					(part.constraint ? " extends " + describe(part.constraint) : "") +
					(part.default ? " = " + describe(part.default) : "")
				);
			if (ts.isArrayTypeNode(part)) return describe(part.elementType) + "[]";
			if (ts.isTupleTypeNode(part)) return "[" + part.elements.map(describe).join(", ") + "]";
			if (ts.isNamedTupleMember(part)) return field(part);
			if (ts.isOptionalTypeNode(part)) return describe(part.type) + "?";
			if (ts.isRestTypeNode(part)) return "..." + describe(part.type);
			if (ts.isTypeLiteralNode(part))
				return part.members.length
					? "{ " + part.members.map(member).join("; ") + "; }"
					: "{}";
			if (ts.isFunctionTypeNode(part)) return signature(part, true);
			if (ts.isConstructorTypeNode(part))
				return modifiers(part) + "new " + signature(part, true);
			if (ts.isParenthesizedTypeNode(part)) return "(" + describe(part.type) + ")";
			if (ts.isUnionTypeNode(part)) return part.types.map(describe).join(" | ");
			if (ts.isIntersectionTypeNode(part)) return part.types.map(describe).join(" & ");
			if (ts.isTypeOperatorNode(part))
				return ts.tokenToString(part.operator) + " " + describe(part.type);
			if (ts.isTypeQueryNode(part)) {
				const original = ts.getOriginalNode(part);
				const query =
					original !== part && ts.isTypeQueryNode(original)
						? typeNode(checker.getTypeFromTypeNode(original))
						: part;
				if (!query || !ts.isTypeQueryNode(query)) return describe(query);
				return "typeof " + describe(query.exprName) + generics(query.typeArguments);
			}
			if (ts.isThisTypeNode(part)) return "this";
			if (ts.isTypePredicateNode(part))
				return (
					(part.assertsModifier ? "asserts " : "") +
					describe(part.parameterName) +
					(part.type ? " is " + describe(part.type) : "")
				);
			if (ts.isIndexedAccessTypeNode(part))
				return describe(part.objectType) + "[" + describe(part.indexType) + "]";
			if (ts.isConditionalTypeNode(part))
				return (
					describe(part.checkType) +
					" extends " +
					describe(part.extendsType) +
					" ? " +
					describe(part.trueType) +
					" : " +
					describe(part.falseType)
				);
			if (ts.isInferTypeNode(part)) return "infer " + describe(part.typeParameter);
			if (ts.isMappedTypeNode(part)) return mappedType(part);
			if (ts.isTemplateLiteralTypeNode(part))
				return (
					"`..." +
					part.templateSpans.map((span) => "${" + describe(span.type) + "}...").join("") +
					"`"
				);
			if (ts.isImportTypeNode(part))
				return (
					(part.isTypeOf ? "typeof " : "") +
					"import(...)" +
					(part.qualifier ? "." + describe(part.qualifier) : "") +
					generics(part.typeArguments)
				);
			if (ts.isLiteralTypeNode(part)) return ts.tokenToString(part.literal.kind) ?? "...";
			return ts.tokenToString(part.kind) ?? "...";
		}
		if (!predicate) return bound(describe(node));
		const asserts =
			predicate.kind === ts.TypePredicateKind.AssertsIdentifier ||
			predicate.kind === ts.TypePredicateKind.AssertsThis;
		const guard = ts.factory.createTypePredicateNode(
			asserts ? ts.factory.createToken(ts.SyntaxKind.AssertsKeyword) : undefined,
			predicate.parameterName ?? ts.factory.createThisTypeNode(),
			node,
		);
		return bound(describe(guard));
	}
	return { bindingName, typeText };
};
