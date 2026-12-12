      *================================================================*
      * EDGE CASE: MALFORMED.cbl                                       *
      * INTENTIONALLY INCOMPLETE / UNSUPPORTED SYNTAX FOR VALIDATION   *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BROKENPGM.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-BAD-VAR                  PIC X(10.
       PROCEDURE DIVISION.
           EXEC CICS SEND MAP('BADMAP') END-EXEC.
           THIS IS NOT VALID COBOL SYNTAX %%%
           STOP RUN.
