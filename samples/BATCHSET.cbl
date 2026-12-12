      *================================================================*
      * PROGRAM: BATCHSET.cbl                                          *
      * NIGHTLY BATCH SETTLEMENT ORCHESTRATOR                          *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BATCHSET.
       AUTHOR. COGNIVEX-SAMPLES.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT TXN-INPUT-FILE ASSIGN TO 'DAILYTXN.DAT'
               ORGANIZATION IS LINE SEQUENTIAL.

       DATA DIVISION.
       FILE SECTION.
       FD  TXN-INPUT-FILE.
       01  TXN-RECORD.
           05  TXN-ACCT-ID             PIC X(10).
           05  TXN-TYPE                PIC X(03).
           05  TXN-AMT                 PIC S9(09)V99 COMP-3.

       WORKING-STORAGE SECTION.
       COPY CUSTCOPY.
       01  WS-BATCH-EOF                PIC X(01) VALUE 'N'.
       01  WS-HIGH-VALUE-THRESHOLD     PIC S9(09)V99 COMP-3
                                       VALUE 100000.00.

       PROCEDURE DIVISION.
       0000-BATCH-MAIN SECTION.
       0100-RUN-SETTLEMENT.
           OPEN INPUT TXN-INPUT-FILE.
           PERFORM 0200-PROCESS-TXNS UNTIL WS-BATCH-EOF = 'Y'.
           CLOSE TXN-INPUT-FILE.
           CALL 'RPTGEN'.
           STOP RUN.

       0200-PROCESS-TXNS SECTION.
       0210-DISPATCH-TXN.
           READ TXN-INPUT-FILE
               AT END MOVE 'Y' TO WS-BATCH-EOF
               NOT AT END
                   IF TXN-AMT > WS-HIGH-VALUE-THRESHOLD
                       CALL 'ACCTMGR'
                   END-IF
           END-READ.
