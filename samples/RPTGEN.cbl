      *================================================================*
      * PROGRAM: RPTGEN.cbl                                            *
      * END-OF-DAY PORTFOLIO SUMMARY REPORT GENERATOR                  *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. RPTGEN.
       AUTHOR. COGNIVEX-SAMPLES.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT LOAN-LEDGER-FILE ASSIGN TO 'LOANLEDG.DAT'
               ORGANIZATION IS LINE SEQUENTIAL.
           SELECT REPORT-OUT-FILE ASSIGN TO 'PORTFOLIO.RPT'
               ORGANIZATION IS LINE SEQUENTIAL.

       DATA DIVISION.
       FILE SECTION.
       FD  LOAN-LEDGER-FILE.
       01  LOAN-LEDGER-REC.
           05  LL-ACCT-ID              PIC X(10).
           05  LL-APPROVED-AMT         PIC S9(09)V99 COMP-3.
           05  LL-RATE                 PIC 9(02)V9(04).

       FD  REPORT-OUT-FILE.
       01  REPORT-LINE                 PIC X(80).

       WORKING-STORAGE SECTION.
       01  WS-TOTAL-EXPOSURE           PIC S9(11)V99 COMP-3 VALUE ZERO.
       01  WS-EOF-FLAG                 PIC X(01) VALUE 'N'.
       01  WS-AUDIT-DATA.
           05  WS-RG-PROG              PIC X(08) VALUE 'RPTGEN  '.
           05  WS-RG-CODE              PIC X(06) VALUE 'RP0001'.
           05  WS-RG-ACCT              PIC X(10) VALUE 'BATCH     '.
           05  WS-RG-TEXT              PIC X(60)
               VALUE 'PORTFOLIO REPORT GENERATED'.

       PROCEDURE DIVISION.
       0000-RPT-MAIN SECTION.
       0100-BUILD-REPORT.
           OPEN INPUT LOAN-LEDGER-FILE.
           OPEN OUTPUT REPORT-OUT-FILE.
           PERFORM 0200-ACCUMULATE-LOANS UNTIL WS-EOF-FLAG = 'Y'.
           CLOSE LOAN-LEDGER-FILE.
           CLOSE REPORT-OUT-FILE.
           CALL 'AUDITLOG' USING WS-AUDIT-DATA.
           STOP RUN.

       0200-ACCUMULATE-LOANS SECTION.
       0210-READ-LEDGER.
           READ LOAN-LEDGER-FILE
               AT END MOVE 'Y' TO WS-EOF-FLAG
               NOT AT END
                   ADD LL-APPROVED-AMT TO WS-TOTAL-EXPOSURE
                   WRITE REPORT-LINE FROM LOAN-LEDGER-REC
           END-READ.
