      *================================================================*
      * PROGRAM: AUDITLOG.cbl                                          *
      * SHARED ENTERPRISE AUDIT TRAIL LOGGER                           *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. AUDITLOG.
       AUTHOR. COGNIVEX-SAMPLES.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT AUDIT-LOG-FILE ASSIGN TO 'AUDITLOG.DAT'
               ORGANIZATION IS LINE SEQUENTIAL.

       DATA DIVISION.
       FILE SECTION.
       FD  AUDIT-LOG-FILE.
       01  AUDIT-LOG-REC.
           05  AUD-TIMESTAMP           PIC X(20).
           05  AUD-PROGRAM-NAME        PIC X(08).
           05  AUD-EVENT-CODE          PIC X(06).
           05  AUD-ACCT-ID             PIC X(10).
           05  AUD-MESSAGE             PIC X(60).

       WORKING-STORAGE SECTION.
       01  WS-AUDIT-COUNT              PIC 9(07) VALUE ZERO.

       LINKAGE SECTION.
       01  LK-AUDIT-PARAM.
           05  LK-PROG-NAME            PIC X(08).
           05  LK-EVENT-CODE           PIC X(06).
           05  LK-ACCT-ID              PIC X(10).
           05  LK-MSG-TEXT             PIC X(60).

       PROCEDURE DIVISION USING LK-AUDIT-PARAM.
       0000-AUDIT-MAIN SECTION.
       0100-WRITE-ENTRY.
           OPEN EXTEND AUDIT-LOG-FILE.
           MOVE '2026-12-13T00:00:00Z' TO AUD-TIMESTAMP.
           MOVE LK-PROG-NAME TO AUD-PROGRAM-NAME.
           MOVE LK-EVENT-CODE TO AUD-EVENT-CODE.
           MOVE LK-ACCT-ID TO AUD-ACCT-ID.
           MOVE LK-MSG-TEXT TO AUD-MESSAGE.
           WRITE AUDIT-LOG-REC.
           ADD 1 TO WS-AUDIT-COUNT.
           CLOSE AUDIT-LOG-FILE.
           GOBACK.
