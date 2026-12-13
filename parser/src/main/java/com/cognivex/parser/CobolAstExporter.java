package com.cognivex.parser;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import io.proleap.cobol.asg.metamodel.ASGElement;
import io.proleap.cobol.asg.metamodel.CompilationUnit;
import io.proleap.cobol.asg.metamodel.Program;
import io.proleap.cobol.asg.metamodel.ProgramUnit;
import io.proleap.cobol.asg.metamodel.call.Call;
import io.proleap.cobol.asg.metamodel.call.DataDescriptionEntryCall;
import io.proleap.cobol.asg.metamodel.call.FileControlEntryCall;
import io.proleap.cobol.asg.metamodel.call.SectionCall;
import io.proleap.cobol.asg.metamodel.data.DataDivision;
import io.proleap.cobol.asg.metamodel.data.datadescription.DataDescriptionEntry;
import io.proleap.cobol.asg.metamodel.data.datadescription.DataDescriptionEntryContainer;
import io.proleap.cobol.asg.metamodel.data.datadescription.DataDescriptionEntryGroup;
import io.proleap.cobol.asg.metamodel.data.file.FileDescriptionEntry;
import io.proleap.cobol.asg.metamodel.data.file.FileSection;
import io.proleap.cobol.asg.metamodel.environment.EnvironmentDivision;
import io.proleap.cobol.asg.metamodel.environment.inputoutput.InputOutputSection;
import io.proleap.cobol.asg.metamodel.environment.inputoutput.filecontrol.FileControlEntry;
import io.proleap.cobol.asg.metamodel.environment.inputoutput.filecontrol.FileControlParagraph;
import io.proleap.cobol.asg.metamodel.identification.IdentificationDivision;
import io.proleap.cobol.asg.metamodel.procedure.Paragraph;
import io.proleap.cobol.asg.metamodel.procedure.ProcedureDivision;
import io.proleap.cobol.asg.metamodel.procedure.Section;
import io.proleap.cobol.asg.metamodel.procedure.Statement;
import io.proleap.cobol.asg.metamodel.procedure.call.CallStatement;
import io.proleap.cobol.asg.metamodel.procedure.evaluate.EvaluateStatement;
import io.proleap.cobol.asg.metamodel.procedure.evaluate.WhenPhrase;
import io.proleap.cobol.asg.metamodel.procedure.execcics.ExecCicsStatement;
import io.proleap.cobol.asg.metamodel.procedure.execsql.ExecSqlStatement;
import io.proleap.cobol.asg.metamodel.procedure.execsqlims.ExecSqlImsStatement;
import io.proleap.cobol.asg.metamodel.procedure.ifstmt.IfStatement;
import io.proleap.cobol.asg.metamodel.procedure.perform.PerformProcedureStatement;
import io.proleap.cobol.asg.metamodel.procedure.perform.PerformStatement;
import io.proleap.cobol.asg.metamodel.procedure.read.ReadStatement;
import io.proleap.cobol.asg.metamodel.procedure.rewrite.RewriteStatement;
import io.proleap.cobol.asg.metamodel.procedure.write.WriteStatement;
import io.proleap.cobol.asg.metamodel.valuestmt.LiteralValueStmt;
import io.proleap.cobol.asg.metamodel.valuestmt.ValueStmt;
import io.proleap.cobol.asg.params.CobolParserParams;
import io.proleap.cobol.asg.params.impl.CobolParserParamsImpl;
import io.proleap.cobol.asg.runner.impl.CobolParserRunnerImpl;
import io.proleap.cobol.preprocessor.CobolPreprocessor.CobolSourceFormatEnum;
import org.antlr.v4.runtime.CharStream;
import org.antlr.v4.runtime.CommonTokenStream;
import org.antlr.v4.runtime.ParserRuleContext;
import org.antlr.v4.runtime.misc.Interval;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Parses a COBOL source file using ProLeap's ANTLR4-backed ASG parser and writes
 * normalized JSON preserving original vs. expanded line provenance, operator whitespace,
 * dynamic CALL separation, and ordered PERFORM THRU control-flow ranges.
 */
public class CobolAstExporter {

    private static final ObjectMapper MAPPER = new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);
    private static final Pattern COPY_START_RE = Pattern.compile("\\bCOPY\\s+['\"]?([A-Za-z0-9_\\-]+)['\"]?", Pattern.CASE_INSENSITIVE);
    private static final List<String> COPY_EXTENSIONS = Arrays.asList(".cpy", ".CPY", ".cbl", ".CBL", ".cob", ".COB", "");

    private record OrigLine(String sourceFile, int originalLine, String normalized, boolean ambiguous) {}
    private record SourceLoc(String sourceFile, Integer originalLine, boolean available, int expandedLine) {}

    public static void main(String[] args) throws Exception {
        String filePath = null;
        List<String> copybookDirs = new ArrayList<>();
        CobolSourceFormatEnum format = CobolSourceFormatEnum.FIXED;

        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--file" -> {
                    if (i + 1 < args.length) filePath = args[++i];
                }
                case "--copybook-dir" -> {
                    if (i + 1 < args.length) copybookDirs.add(args[++i]);
                }
                case "--format" -> {
                    if (i + 1 < args.length) format = CobolSourceFormatEnum.valueOf(args[++i].toUpperCase());
                }
                default -> {
                    // Ignore unknown flags gracefully
                }
            }
        }

        if (filePath == null) {
            emitError("unknown", "Missing required --file argument", 2);
            return;
        }

        File inputFile = new File(filePath);
        if (!inputFile.exists() || !inputFile.isFile()) {
            emitError(filePath, "COBOL source file not found: " + filePath, 2);
            return;
        }

        try {
            CobolParserParams params = new CobolParserParamsImpl();
            params.setCharset(StandardCharsets.UTF_8);
            params.setIgnoreSyntaxErrors(false);
            params.setCopyBookExtensions(Arrays.asList("cpy", "CPY", "cbl", "CBL", "cob", "COB", ""));

            List<File> copyDirs = new ArrayList<>();
            if (inputFile.getParentFile() != null) {
                copyDirs.add(inputFile.getParentFile());
            }
            for (String dirArg : copybookDirs) {
                if (dirArg != null && !dirArg.isBlank()) {
                    File cbDir = new File(dirArg);
                    if (cbDir.exists() && cbDir.isDirectory() && !copyDirs.contains(cbDir)) {
                        copyDirs.add(cbDir);
                    }
                }
            }
            params.setCopyBookDirectories(copyDirs);

            Program program = new CobolParserRunnerImpl().analyzeFile(inputFile, format, params);
            Map<String, Object> output = extractProgram(program, inputFile, copyDirs, format);
            System.out.println(MAPPER.writeValueAsString(output));
        } catch (Throwable ex) {
            emitError(inputFile.getName(), ex.getClass().getSimpleName() + ": " + ex.getMessage(), 2);
        }
    }

    private static void emitError(String file, String message, int exitCode) throws Exception {
        Map<String, Object> err = new LinkedHashMap<>();
        err.put("status", "error");
        err.put("file", file);
        err.put("parser", "proleap-cobol-parser:2.4.0");
        err.put("error", message);
        System.out.println(MAPPER.writeValueAsString(err));
        System.exit(exitCode);
    }

    private static Map<String, Object> extractProgram(
            Program program,
            File inputFile,
            List<File> copyDirs,
            CobolSourceFormatEnum format
    ) throws IOException {
        Map<String, Object> root = new LinkedHashMap<>();
        root.put("status", "ok");
        root.put("file", inputFile.getName());
        root.put("format", format.name());
        root.put("parser", "proleap-cobol-parser:2.4.0");

        List<CompilationUnit> units = program.getCompilationUnits();
        if (units.isEmpty() || units.get(0).getProgramUnit() == null) {
            root.put("status", "error");
            root.put("error", "No COBOL compilation unit / PROGRAM-ID found.");
            return root;
        }

        CompilationUnit unit = units.get(0);
        ProgramUnit pu = unit.getProgramUnit();
        CommonTokenStream tokens = unit.getTokens();
        List<String> unitLines = unit.getLines() != null ? unit.getLines() : Collections.emptyList();
        List<String> rawLines = Files.readAllLines(inputFile.toPath(), StandardCharsets.UTF_8);

        Map<Integer, SourceLoc> sourceMap = buildSourceMap(inputFile, copyDirs, format, unitLines);

        String programId = inputFile.getName().replaceFirst("\\.[^.]+$", "").toUpperCase();
        String author = null;
        IdentificationDivision idDiv = pu.getIdentificationDivision();
        if (idDiv != null) {
            if (idDiv.getProgramIdParagraph() != null && idDiv.getProgramIdParagraph().getName() != null) {
                programId = idDiv.getProgramIdParagraph().getName().trim().toUpperCase();
            }
            if (idDiv.getAuthorParagraph() != null && idDiv.getAuthorParagraph().getCtx() != null) {
                author = cleanText(extractExpression(idDiv.getAuthorParagraph().getCtx(), tokens))
                        .replace("*>CE", "")
                        .replaceFirst("(?i)^AUTHOR\\.?\\s*", "")
                        .trim()
                        .replaceAll("\\.+$", "")
                        .trim();
            }
        }
        root.put("programId", programId);
        root.put("author", author);
        root.put("lineCount", rawLines.size());
        root.put("expandedLineCount", unitLines.size());

        String mainFileName = inputFile.getName();

        List<Map<String, Object>> files = new ArrayList<>();
        Map<String, String> recordToFile = new LinkedHashMap<>();
        EnvironmentDivision envDiv = pu.getEnvironmentDivision();
        if (envDiv != null && envDiv.getInputOutputSection() != null) {
            InputOutputSection ioSec = envDiv.getInputOutputSection();
            FileControlParagraph fcp = ioSec.getFileControlParagraph();
            if (fcp != null) {
                for (FileControlEntry fce : fcp.getFileControlEntries()) {
                    Map<String, Object> fileMap = new LinkedHashMap<>();
                    String logicalName = safeUpper(fce.getName());
                    fileMap.put("logicalName", logicalName);
                    String assignedTo = null;
                    if (fce.getAssignClause() != null && fce.getAssignClause().getToValueStmt() != null) {
                        Object val = fce.getAssignClause().getToValueStmt().getValue();
                        assignedTo = val != null
                                ? stripQuotes(val.toString())
                                : stripQuotes(extractExpression(fce.getAssignClause().getToValueStmt().getCtx(), tokens));
                    }
                    fileMap.put("assignedTo", assignedTo);
                    attachLines(fileMap, fce.getCtx(), unitLines, sourceMap, mainFileName);
                    files.add(fileMap);
                }
            }
        }

        List<Map<String, Object>> variables = new ArrayList<>();
        List<Map<String, Object>> variableUsages = new ArrayList<>();
        Set<String> seenVarKeys = new LinkedHashSet<>();
        Set<String> seenUsageKeys = new LinkedHashSet<>();

        DataDivision dataDiv = pu.getDataDivision();
        if (dataDiv != null) {
            FileSection fileSec = dataDiv.getFileSection();
            if (fileSec != null) {
                for (FileDescriptionEntry fde : fileSec.getFileDescriptionEntries()) {
                    String fdName = safeUpper(fde.getName());
                    for (DataDescriptionEntry dde : fde.getRootDataDescriptionEntries()) {
                        if (dde.getName() != null) {
                            recordToFile.put(safeUpper(dde.getName()), fdName);
                        }
                    }
                    collectVariables(fde, "FILE", fdName, variables, variableUsages, seenVarKeys, seenUsageKeys, unitLines, sourceMap, mainFileName);
                }
            }
            if (dataDiv.getWorkingStorageSection() != null) {
                collectVariables(dataDiv.getWorkingStorageSection(), "WORKING-STORAGE", null, variables, variableUsages, seenVarKeys, seenUsageKeys, unitLines, sourceMap, mainFileName);
            }
            if (dataDiv.getLinkageSection() != null) {
                collectVariables(dataDiv.getLinkageSection(), "LINKAGE", null, variables, variableUsages, seenVarKeys, seenUsageKeys, unitLines, sourceMap, mainFileName);
            }
            if (dataDiv.getLocalStorageSection() != null) {
                collectVariables(dataDiv.getLocalStorageSection(), "LOCAL-STORAGE", null, variables, variableUsages, seenVarKeys, seenUsageKeys, unitLines, sourceMap, mainFileName);
            }
        }

        List<Map<String, Object>> sections = new ArrayList<>();
        List<Map<String, Object>> paragraphs = new ArrayList<>();
        List<Map<String, Object>> calls = new ArrayList<>();
        List<Map<String, Object>> performs = new ArrayList<>();
        List<Map<String, Object>> fileOps = new ArrayList<>();
        List<Map<String, Object>> businessRules = new ArrayList<>();
        List<Map<String, Object>> unsupported = new ArrayList<>();

        ProcedureDivision procDiv = pu.getProcedureDivision();
        if (procDiv != null) {
            List<String> orderedSections = new ArrayList<>();
            List<String> orderedParagraphs = new ArrayList<>();
            for (Section sec : procDiv.getSections()) {
                orderedSections.add(safeUpper(sec.getName()));
                for (Paragraph para : sec.getParagraphs()) {
                    orderedParagraphs.add(safeUpper(para.getName()));
                }
            }
            for (Paragraph para : procDiv.getRootParagraphs()) {
                orderedParagraphs.add(safeUpper(para.getName()));
            }

            for (Section sec : procDiv.getSections()) {
                Map<String, Object> secMap = new LinkedHashMap<>();
                String secName = safeUpper(sec.getName());
                secMap.put("name", secName);
                attachLines(secMap, sec.getCtx(), unitLines, sourceMap, mainFileName);
                sections.add(secMap);

                for (Paragraph para : sec.getParagraphs()) {
                    extractParagraph(para, secName, paragraphs, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
                for (Statement stmt : sec.getStatements()) {
                    extractStatement(stmt, secName, null, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }

            for (Paragraph para : procDiv.getRootParagraphs()) {
                extractParagraph(para, null, paragraphs, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
            }
            for (Statement stmt : procDiv.getStatements()) {
                extractStatement(stmt, null, null, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
            }
        }

        root.put("files", files);
        root.put("variables", variables);
        root.put("variableUsages", variableUsages);
        root.put("sections", sections);
        root.put("paragraphs", paragraphs);
        root.put("calls", calls);
        root.put("performs", performs);
        root.put("fileOps", fileOps);
        root.put("businessRules", businessRules);
        root.put("unsupportedConstructs", unsupported);
        return root;
    }

    private static Map<Integer, SourceLoc> buildSourceMap(
            File inputFile,
            List<File> copyDirs,
            CobolSourceFormatEnum format,
            List<String> unitLines
    ) throws IOException {
        List<OrigLine> expandedStream = new ArrayList<>();
        Set<Path> stack = new HashSet<>();
        expandFileRecursively(inputFile.toPath(), copyDirs, format, false, stack, expandedStream);

        Map<Integer, SourceLoc> map = new LinkedHashMap<>();
        int origIdx = 0;
        for (int u = 0; u < unitLines.size(); u++) {
            int expLineNo = u + 1;
            String uNorm = normalizeLine(unitLines.get(u), format);

            if (origIdx < expandedStream.size()) {
                OrigLine direct = expandedStream.get(origIdx);
                if (linesEquivalent(uNorm, direct.normalized())) {
                    map.put(expLineNo, new SourceLoc(direct.sourceFile(), direct.originalLine(), !direct.ambiguous(), expLineNo));
                    origIdx++;
                    continue;
                }

                // Bounded lookahead to re-synchronize across inserted/dropped blank or COPY-directive lines
                int matchedOffset = -1;
                int maxLook = Math.min(8, expandedStream.size() - origIdx);
                for (int k = 1; k < maxLook; k++) {
                    if (linesEquivalent(uNorm, expandedStream.get(origIdx + k).normalized())) {
                        matchedOffset = k;
                        break;
                    }
                }
                if (matchedOffset > 0) {
                    origIdx += matchedOffset;
                    OrigLine matched = expandedStream.get(origIdx);
                    map.put(expLineNo, new SourceLoc(matched.sourceFile(), matched.originalLine(), !matched.ambiguous(), expLineNo));
                    origIdx++;
                    continue;
                }
            }
            // Do not guess an original line when alignment fails or COPY REPLACING altered text
            map.put(expLineNo, new SourceLoc(null, null, false, expLineNo));
        }
        return map;
    }

    private static void expandFileRecursively(
            Path filePath,
            List<File> copyDirs,
            CobolSourceFormatEnum format,
            boolean forceAmbiguous,
            Set<Path> stack,
            List<OrigLine> out
    ) throws IOException {
        Path canonical = filePath.toAbsolutePath().normalize();
        if (!stack.add(canonical)) {
            return;
        }
        try {
            List<String> rawLines = Files.readAllLines(canonical, StandardCharsets.UTF_8);
            String fname = canonical.getFileName().toString();
            int i = 0;
            while (i < rawLines.size()) {
                String raw = rawLines.get(i);
                int lineNum = i + 1;
                if (!isCommentLine(raw, format)) {
                    Matcher m = COPY_START_RE.matcher(stripSequenceAndIndicator(raw, format));
                    if (m.find()) {
                        String cbName = m.group(1).toUpperCase();
                        StringBuilder copyStmt = new StringBuilder(raw);
                        int j = i;
                        while (!copyStmt.toString().contains(".") && j + 1 < rawLines.size()) {
                            j++;
                            copyStmt.append(" ").append(rawLines.get(j));
                        }
                        boolean hasReplacing = copyStmt.toString().toUpperCase().contains("REPLACING");
                        File resolvedCb = findCopybook(cbName, copyDirs);
                        if (resolvedCb != null) {
                            expandFileRecursively(
                                    resolvedCb.toPath(),
                                    copyDirs,
                                    format,
                                    forceAmbiguous || hasReplacing,
                                    stack,
                                    out
                            );
                        } else {
                            out.add(new OrigLine(fname, lineNum, normalizeLine(raw, format), true));
                        }
                        i = j + 1;
                        continue;
                    }
                }
                out.add(new OrigLine(fname, lineNum, normalizeLine(raw, format), forceAmbiguous));
                i++;
            }
        } finally {
            stack.remove(canonical);
        }
    }

    private static File findCopybook(String copybookName, List<File> copyDirs) {
        for (File dir : copyDirs) {
            for (String ext : COPY_EXTENSIONS) {
                File exact = new File(dir, copybookName + ext);
                if (exact.exists() && exact.isFile()) return exact;
                File lower = new File(dir, copybookName.toLowerCase() + ext);
                if (lower.exists() && lower.isFile()) return lower;
            }
            File[] entries = dir.listFiles();
            if (entries != null) {
                for (File f : entries) {
                    if (!f.isFile()) continue;
                    String fn = f.getName();
                    for (String ext : COPY_EXTENSIONS) {
                        if (fn.equalsIgnoreCase(copybookName + ext)) {
                            return f;
                        }
                    }
                }
            }
        }
        return null;
    }

    private static boolean isCommentLine(String raw, CobolSourceFormatEnum format) {
        if (format == CobolSourceFormatEnum.FIXED && raw.length() >= 7) {
            char ind = raw.charAt(6);
            if (ind == '*' || ind == '/') return true;
        }
        return raw.trim().startsWith("*>");
    }

    private static String stripSequenceAndIndicator(String raw, CobolSourceFormatEnum format) {
        if (format == CobolSourceFormatEnum.FIXED && raw.length() >= 7) {
            return raw.substring(6);
        }
        return raw;
    }

    private static String normalizeLine(String raw, CobolSourceFormatEnum format) {
        String s = raw == null ? "" : raw;
        if (format == CobolSourceFormatEnum.FIXED && s.length() > 6) {
            s = s.substring(6);
        }
        s = s.trim();
        if (s.startsWith("*>")) {
            s = s.substring(2).trim();
        } else if (s.startsWith("*") || s.startsWith("/")) {
            s = s.substring(1).trim();
        }
        return s.replaceAll("\\s+", " ").toUpperCase();
    }

    private static boolean linesEquivalent(String a, String b) {
        if (a.equals(b)) return true;
        if (a.isEmpty() || b.isEmpty()) return a.isEmpty() && b.isEmpty();
        return a.replace(" ", "").equals(b.replace(" ", ""));
    }

    private static void collectVariables(
            DataDescriptionEntryContainer container,
            String storageSection,
            String fdFileName,
            List<Map<String, Object>> variables,
            List<Map<String, Object>> variableUsages,
            Set<String> seenVarKeys,
            Set<String> seenUsageKeys,
            List<String> unitLines,
            Map<Integer, SourceLoc> sourceMap,
            String mainFileName
    ) {
        for (DataDescriptionEntry dde : container.getDataDescriptionEntries()) {
            String rawName = dde.getName();
            if (rawName == null || rawName.isBlank()) continue;
            String varName = safeUpper(rawName);
            Integer level = dde.getLevelNumber();
            String uniqueKey = storageSection + ":" + level + ":" + varName;

            if (!seenVarKeys.contains(uniqueKey)) {
                seenVarKeys.add(uniqueKey);
                Map<String, Object> varMap = new LinkedHashMap<>();
                varMap.put("name", varName);
                varMap.put("level", level);
                varMap.put("storageSection", storageSection);
                varMap.put("fileName", fdFileName);
                varMap.put("parentName", dde.getParentDataDescriptionEntryGroup() != null
                        ? safeUpper(dde.getParentDataDescriptionEntryGroup().getName())
                        : null);

                String picture = null;
                String redefines = null;
                if (dde instanceof DataDescriptionEntryGroup grp) {
                    if (grp.getPictureClause() != null) {
                        picture = grp.getPictureClause().getPictureString();
                    }
                    if (grp.getRedefinesClause() != null && grp.getRedefinesClause().getCtx() != null) {
                        redefines = grp.getRedefinesClause().getCtx().getText();
                    }
                }
                varMap.put("picture", picture);
                varMap.put("redefines", redefines);
                attachLines(varMap, dde.getCtx(), unitLines, sourceMap, mainFileName);
                variables.add(varMap);
            }

            if (dde.getCalls() != null) {
                for (DataDescriptionEntryCall call : dde.getCalls()) {
                    ScopeCtx sc = findEnclosingScope(call);
                    if (sc.paragraph != null || sc.section != null) {
                        String usageKey = varName + "|" + sc.section + "|" + sc.paragraph;
                        if (!seenUsageKeys.contains(usageKey)) {
                            seenUsageKeys.add(usageKey);
                            Map<String, Object> u = new LinkedHashMap<>();
                            u.put("variable", varName);
                            u.put("section", sc.section);
                            u.put("paragraph", sc.paragraph);
                            attachLines(u, call.getCtx(), unitLines, sourceMap, mainFileName);
                            variableUsages.add(u);
                        }
                    }
                }
            }
        }
    }

    private static void extractParagraph(
            Paragraph para,
            String sectionName,
            List<Map<String, Object>> paragraphs,
            List<Map<String, Object>> calls,
            List<Map<String, Object>> performs,
            List<Map<String, Object>> fileOps,
            List<Map<String, Object>> businessRules,
            List<Map<String, Object>> unsupported,
            Map<String, String> recordToFile,
            List<String> unitLines,
            CommonTokenStream tokens,
            Map<Integer, SourceLoc> sourceMap,
            String mainFileName,
            List<String> orderedSections,
            List<String> orderedParagraphs
    ) {
        String paraName = safeUpper(para.getName());
        Map<String, Object> paraMap = new LinkedHashMap<>();
        paraMap.put("name", paraName);
        paraMap.put("section", sectionName);
        attachLines(paraMap, para.getCtx(), unitLines, sourceMap, mainFileName);
        paragraphs.add(paraMap);

        for (Statement stmt : para.getStatements()) {
            extractStatement(stmt, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
        }
    }

    private static void extractStatement(
            Statement stmt,
            String sectionName,
            String paraName,
            List<Map<String, Object>> calls,
            List<Map<String, Object>> performs,
            List<Map<String, Object>> fileOps,
            List<Map<String, Object>> businessRules,
            List<Map<String, Object>> unsupported,
            Map<String, String> recordToFile,
            List<String> unitLines,
            CommonTokenStream tokens,
            Map<Integer, SourceLoc> sourceMap,
            String mainFileName,
            List<String> orderedSections,
            List<String> orderedParagraphs
    ) {
        if (stmt instanceof CallStatement callStmt) {
            ValueStmt progVal = callStmt.getProgramValueStmt();
            if (progVal != null) {
                boolean isStaticLiteral = progVal instanceof LiteralValueStmt;
                Object val = progVal.getValue();
                if (isStaticLiteral && val != null && !val.toString().isBlank()) {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("callKind", "static");
                    m.put("resolutionStatus", "static_literal");
                    m.put("targetProgram", safeUpper(stripQuotes(val.toString())));
                    m.put("section", sectionName);
                    m.put("paragraph", paraName);
                    attachLines(m, callStmt.getCtx(), unitLines, sourceMap, mainFileName);
                    calls.add(m);
                } else {
                    String expr = safeUpper(stripQuotes(extractExpression(progVal.getCtx(), tokens)));
                    if (expr != null && !expr.isBlank()) {
                        Map<String, Object> m = new LinkedHashMap<>();
                        m.put("callKind", "dynamic");
                        m.put("resolutionStatus", "dynamic_unresolved");
                        m.put("targetProgram", null);
                        m.put("targetExpression", expr);
                        m.put("section", sectionName);
                        m.put("paragraph", paraName);
                        attachLines(m, callStmt.getCtx(), unitLines, sourceMap, mainFileName);
                        calls.add(m);
                    }
                }
            }
        } else if (stmt instanceof PerformStatement perfStmt) {
            PerformProcedureStatement pps = perfStmt.getPerformProcedureStatement();
            if (pps != null && pps.getCalls() != null && !pps.getCalls().isEmpty()) {
                String perfExpr = extractExpression(pps.getCtx(), tokens).toUpperCase();
                boolean isThru = perfExpr.matches(".*\\b(?:THRU|THROUGH)\\b.*");

                if (isThru && pps.getCalls().size() >= 2) {
                    Call startUnwrapped = pps.getCalls().get(0).unwrap();
                    Call endUnwrapped = pps.getCalls().get(pps.getCalls().size() - 1).unwrap();
                    boolean isSectionRange = startUnwrapped instanceof SectionCall;
                    String targetType = isSectionRange ? "SECTION" : "PARAGRAPH";
                    String startName = safeUpper(startUnwrapped.getName());
                    String endName = safeUpper(endUnwrapped.getName());

                    List<String> pool = isSectionRange ? orderedSections : orderedParagraphs;
                    int idxStart = pool.indexOf(startName);
                    int idxEnd = pool.indexOf(endName);

                    if (idxStart >= 0 && idxEnd >= idxStart) {
                        for (int k = idxStart; k <= idxEnd; k++) {
                            String tgt = pool.get(k);
                            Map<String, Object> m = new LinkedHashMap<>();
                            m.put("target", tgt);
                            m.put("targetType", targetType);
                            m.put("performKind", "thru_range");
                            m.put("rangeStart", startName);
                            m.put("rangeEnd", endName);
                            m.put("isRangeEndpoint", k == idxStart || k == idxEnd);
                            m.put("resolutionStatus", "resolved_range");
                            m.put("section", sectionName);
                            m.put("paragraph", paraName);
                            attachLines(m, perfStmt.getCtx(), unitLines, sourceMap, mainFileName);
                            performs.add(m);
                        }
                    } else {
                        for (Call c : pps.getCalls()) {
                            Call unwrapped = c.unwrap();
                            Map<String, Object> m = new LinkedHashMap<>();
                            m.put("target", safeUpper(unwrapped.getName()));
                            m.put("targetType", (unwrapped instanceof SectionCall) ? "SECTION" : "PARAGRAPH");
                            m.put("performKind", "thru_range");
                            m.put("rangeStart", startName);
                            m.put("rangeEnd", endName);
                            m.put("isRangeEndpoint", true);
                            m.put("resolutionStatus", "thru_range_unresolved");
                            m.put("section", sectionName);
                            m.put("paragraph", paraName);
                            attachLines(m, perfStmt.getCtx(), unitLines, sourceMap, mainFileName);
                            performs.add(m);
                        }
                    }
                } else {
                    for (Call c : pps.getCalls()) {
                        Call unwrapped = c.unwrap();
                        Map<String, Object> m = new LinkedHashMap<>();
                        m.put("target", safeUpper(unwrapped.getName()));
                        m.put("targetType", (unwrapped instanceof SectionCall) ? "SECTION" : "PARAGRAPH");
                        m.put("performKind", "single");
                        m.put("isRangeEndpoint", true);
                        m.put("resolutionStatus", "resolved");
                        m.put("section", sectionName);
                        m.put("paragraph", paraName);
                        attachLines(m, perfStmt.getCtx(), unitLines, sourceMap, mainFileName);
                        performs.add(m);
                    }
                }
            }
            if (perfStmt.getPerformInlineStatement() != null && perfStmt.getPerformInlineStatement().getStatements() != null) {
                for (Statement inner : perfStmt.getPerformInlineStatement().getStatements()) {
                    extractStatement(inner, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
        } else if (stmt instanceof ReadStatement readStmt) {
            String fileName = resolveFileCall(readStmt.getFileCall(), recordToFile);
            if (fileName != null) {
                Map<String, Object> m = new LinkedHashMap<>();
                m.put("operation", "READS");
                m.put("file", fileName);
                m.put("section", sectionName);
                m.put("paragraph", paraName);
                attachLines(m, readStmt.getCtx(), unitLines, sourceMap, mainFileName);
                fileOps.add(m);
            }
            if (readStmt.getAtEnd() != null) {
                for (Statement s : readStmt.getAtEnd().getStatements()) {
                    extractStatement(s, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
            if (readStmt.getNotAtEndPhrase() != null) {
                for (Statement s : readStmt.getNotAtEndPhrase().getStatements()) {
                    extractStatement(s, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
        } else if (stmt instanceof WriteStatement writeStmt) {
            String fileName = resolveRecordCall(writeStmt.getRecordCall(), recordToFile);
            if (fileName != null) {
                Map<String, Object> m = new LinkedHashMap<>();
                m.put("operation", "WRITES");
                m.put("file", fileName);
                m.put("section", sectionName);
                m.put("paragraph", paraName);
                attachLines(m, writeStmt.getCtx(), unitLines, sourceMap, mainFileName);
                fileOps.add(m);
            }
        } else if (stmt instanceof RewriteStatement rewriteStmt) {
            String fileName = resolveRecordCall(rewriteStmt.getRecordCall(), recordToFile);
            if (fileName != null) {
                Map<String, Object> m = new LinkedHashMap<>();
                m.put("operation", "WRITES");
                m.put("file", fileName);
                m.put("section", sectionName);
                m.put("paragraph", paraName);
                attachLines(m, rewriteStmt.getCtx(), unitLines, sourceMap, mainFileName);
                fileOps.add(m);
            }
        } else if (stmt instanceof IfStatement ifStmt) {
            if (ifStmt.getCondition() != null && ifStmt.getCondition().getCtx() != null) {
                String cond = normalizeWs(extractExpression(ifStmt.getCondition().getCtx(), tokens));
                if (!cond.isBlank()) {
                    Map<String, Object> rule = new LinkedHashMap<>();
                    rule.put("kind", "IF");
                    rule.put("condition", cond);
                    rule.put("section", sectionName);
                    rule.put("paragraph", paraName);
                    attachLines(rule, ifStmt.getCtx(), unitLines, sourceMap, mainFileName);
                    businessRules.add(rule);
                }
            }
            if (ifStmt.getThen() != null) {
                for (Statement s : ifStmt.getThen().getStatements()) {
                    extractStatement(s, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
            if (ifStmt.getElse() != null) {
                for (Statement s : ifStmt.getElse().getStatements()) {
                    extractStatement(s, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
        } else if (stmt instanceof EvaluateStatement evalStmt) {
            String subject = evalStmt.getSelect() != null && evalStmt.getSelect().getCtx() != null
                    ? normalizeWs(extractExpression(evalStmt.getSelect().getCtx(), tokens))
                    : "EVALUATE";
            List<String> branches = new ArrayList<>();
            for (WhenPhrase wp : evalStmt.getWhenPhrases()) {
                if (wp.getCtx() != null) {
                    branches.add(normalizeWs(extractExpression(wp.getCtx(), tokens)));
                }
                for (Statement s : wp.getStatements()) {
                    extractStatement(s, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
            if (evalStmt.getWhenOther() != null) {
                for (Statement s : evalStmt.getWhenOther().getStatements()) {
                    extractStatement(s, sectionName, paraName, calls, performs, fileOps, businessRules, unsupported, recordToFile, unitLines, tokens, sourceMap, mainFileName, orderedSections, orderedParagraphs);
                }
            }
            Map<String, Object> rule = new LinkedHashMap<>();
            rule.put("kind", "EVALUATE");
            rule.put("condition", "EVALUATE " + subject + " (" + branches.size() + " WHEN branches)");
            rule.put("section", sectionName);
            rule.put("paragraph", paraName);
            attachLines(rule, evalStmt.getCtx(), unitLines, sourceMap, mainFileName);
            businessRules.add(rule);
        } else if (stmt instanceof ExecSqlStatement || stmt instanceof ExecCicsStatement || stmt instanceof ExecSqlImsStatement) {
            Map<String, Object> u = new LinkedHashMap<>();
            u.put("construct", String.valueOf(stmt.getStatementType()));
            u.put("section", sectionName);
            u.put("paragraph", paraName);
            u.put("reason", "Embedded EXEC dialect block is flagged for manual review rather than full AST decomposition.");
            if (stmt instanceof ExecSqlStatement && stmt.getCtx() != null) {
                u.put("rawText", cleanText(extractExpression(stmt.getCtx(), tokens)));
            }
            attachLines(u, stmt.getCtx(), unitLines, sourceMap, mainFileName);
            unsupported.add(u);
        }
    }

    private static String extractExpression(ParserRuleContext ctx, CommonTokenStream tokens) {
        if (ctx == null) return "";
        if (ctx.getStart() != null && ctx.getStop() != null) {
            CharStream cs = ctx.getStart().getInputStream();
            int startIdx = ctx.getStart().getStartIndex();
            int stopIdx = ctx.getStop().getStopIndex();
            if (cs != null && startIdx >= 0 && stopIdx >= startIdx) {
                return cs.getText(Interval.of(startIdx, stopIdx));
            }
            if (tokens != null) {
                return tokens.getText(ctx);
            }
        }
        return ctx.getText();
    }

    private static String resolveFileCall(Call call, Map<String, String> recordToFile) {
        if (call == null) return null;
        Call unwrapped = call.unwrap();
        if (unwrapped instanceof FileControlEntryCall fcec && fcec.getFileControlEntry() != null) {
            return safeUpper(fcec.getFileControlEntry().getName());
        }
        String name = safeUpper(unwrapped.getName());
        return recordToFile.getOrDefault(name, name);
    }

    private static String resolveRecordCall(Call call, Map<String, String> recordToFile) {
        if (call == null) return null;
        Call unwrapped = call.unwrap();
        if (unwrapped instanceof DataDescriptionEntryCall ddec && ddec.getDataDescriptionEntry() != null) {
            DataDescriptionEntry dde = ddec.getDataDescriptionEntry();
            DataDescriptionEntryContainer container = dde.getDataDescriptionEntryContainer();
            if (container instanceof FileDescriptionEntry fde) {
                return safeUpper(fde.getName());
            }
        }
        String name = safeUpper(unwrapped.getName());
        return recordToFile.getOrDefault(name, name);
    }

    private record ScopeCtx(String section, String paragraph) {}

    private static ScopeCtx findEnclosingScope(ASGElement el) {
        ASGElement cur = el;
        String para = null;
        String sec = null;
        while (cur != null) {
            if (para == null && cur instanceof Paragraph p) {
                para = safeUpper(p.getName());
            }
            if (sec == null && cur instanceof Section s) {
                sec = safeUpper(s.getName());
            }
            cur = cur.getParent();
        }
        return new ScopeCtx(sec, para);
    }

    private static void attachLines(
            Map<String, Object> target,
            ParserRuleContext ctx,
            List<String> unitLines,
            Map<Integer, SourceLoc> sourceMap,
            String fallbackFile
    ) {
        if (ctx != null && ctx.getStart() != null && ctx.getStop() != null) {
            int expStart = ctx.getStart().getLine();
            int expEnd = ctx.getStop().getLine();
            target.put("expandedStartLine", expStart);
            target.put("expandedEndLine", expEnd);

            SourceLoc sLoc = sourceMap.get(expStart);
            SourceLoc eLoc = sourceMap.get(expEnd);

            if (sLoc != null && sLoc.available()) {
                target.put("sourceFile", sLoc.sourceFile());
                target.put("startLine", sLoc.originalLine());
                Integer resolvedEnd = (eLoc != null && eLoc.available() && sLoc.sourceFile().equals(eLoc.sourceFile()))
                        ? eLoc.originalLine()
                        : sLoc.originalLine();
                target.put("endLine", resolvedEnd);
                target.put("provenanceStatus", "exact");
            } else {
                target.put("sourceFile", fallbackFile);
                target.put("startLine", null);
                target.put("endLine", null);
                target.put("provenanceStatus", "unavailable");
            }

            if (unitLines != null && !unitLines.isEmpty()) {
                int from = Math.max(1, expStart);
                int to = Math.min(unitLines.size(), Math.min(expEnd, from + 10));
                StringBuilder sb = new StringBuilder();
                for (int i = from; i <= to; i++) {
                    if (sb.length() > 0) sb.append("\n");
                    sb.append(unitLines.get(i - 1));
                }
                target.put("snippet", sb.toString());
            }
        } else {
            target.put("sourceFile", fallbackFile);
            target.put("startLine", null);
            target.put("endLine", null);
            target.put("expandedStartLine", null);
            target.put("expandedEndLine", null);
            target.put("provenanceStatus", "unavailable");
        }
    }

    private static String safeUpper(String s) {
        return s == null ? null : s.trim().toUpperCase();
    }

    private static String stripQuotes(String s) {
        if (s == null) return null;
        String trimmed = s.trim();
        if ((trimmed.startsWith("'") && trimmed.endsWith("'")) || (trimmed.startsWith("\"") && trimmed.endsWith("\""))) {
            return trimmed.substring(1, trimmed.length() - 1);
        }
        return trimmed;
    }

    private static String cleanText(String s) {
        return s == null ? null : s.replaceAll("\\s+", " ").trim();
    }

    private static String normalizeWs(String s) {
        if (s == null) return "";
        String t = s.replaceAll("\\s+", " ").trim();
        return t.length() > 160 ? t.substring(0, 157) + "..." : t;
    }
}
