; San2 (PC-98 三國志Ⅱ) MAIN.EXE segment 0A47: 新君主作成's name entry with 注音選字 (tools/san2_zhuyin.py,
; docs/adr/0003). The message window's rows (y): 0x130 "輸入注音 :" and the reading typed, 0x140 the keys,
; 0x150 "候選漢字 :" and eight candidates, 0x170 the name.
;
; A reading is typed on the standard 注音 keyboard (with or without the kana lock), each symbol into its place
; (initial, medial, final); a tone key (space the first tone, 6 3 4 7) lists its characters from ZHUYIN.DAT.
; ← → move along them, ↑ ↓ turn the page, RET or space takes one; a symbol after the tone starts a new
; reading. BS takes back the reading's last symbol (all of it once listed), else the name's last character;
; ESC drops the reading, else the name. A name is up to three characters; RET ends it, and the game asks
; これで (這樣可以嗎) as before.
[map all name.map]
cpu 8086

%assign RELOCS 0
%macro farcall 2                ; a far call into another segment: the build adds its relocation
    call %1:%2
..@RELOC_%[RELOCS]:             ; (..@: keeps the local labels around it local)
%assign RELOCS RELOCS+1
%endmacro

; the game's routines (cdecl, far)
%define LOCATE   0x1b4, 0x7e4   ; (column, y)
%define PUTS     0x1b4, 0xbc6   ; (text)
%define PRINTF   0x1b4, 0xbe8   ; (format, ...)
%define FILL     0x0000, 0x7a2  ; (column, y, columns, rows, colour)
%define GETKEY   0x274, 0x0ea   ; () -> al; the cursor keys 1C → 1D ← 1E ↑ 1F ↓
%define YESNO    0x274, 0x3b0   ; () -> ax: yes
%define WINDOW   0x2c8, 0x180   ; () clears the message window
%define OPEN     0x0000, 0x022  ; (name, mode) -> handle, -1
%define READ     0x0000, 0x04a  ; (handle, buffer, bytes)
%define SEEK     0x0000, 0x0b0  ; (handle, offset low, high, whence)
%define CLOSE    0x0000, 0x036  ; (handle)
; this segment's (near, ending in retf: push cs first)
CLEAR_ROW equ 0x2da             ; clears the candidates' row
LINE      equ 0x2f6             ; (n) clears the window's line n and goes there
PUT_CODE  equ 0x336             ; (code) prints a Shift-JIS character
; DS
MONARCH   equ 0x3de6            ; name buffers; the readings 8 bytes on
VASSAL    equ 0x3df6
PROMPT    equ 0x73fc            ; "  輸入注音 : \n" and the keys (the old reading prompt)
B_ON      equ 0x7468            ; ESC B1: the chosen candidate
B_OFF     equ 0x746e
LABELS    equ 0x749e            ; "\n\n  候選漢字 : \n\n  %s   : "
L_MONARCH equ 0x748e
L_VASSAL  equ 0x7496
GREEN     equ 0x74ba            ; ESC C4
WHITE     equ 0x74c0            ; ESC C7
THIS      equ 0x74c6            ; "這樣", before YESNO
; places
COLUMN    equ 0x33              ; of the reading, the candidates and the name
TOP       equ 0x130
ROW       equ 0x150
NAME_ROW  equ 0x170
PAGE      equ 8
MORE      equ 0x81a8            ; → after a page that has more after it

KEYS      equ 22 * 4 * 14 * 5   ; ZHUYIN.DAT (tools/san2_zhuyin.py)
MAX       equ 64

; --- 0062: the kana reading is not asked: emptied, taken -----------------------------------------------
section reading start=0x62 vstart=0x62
    push bp
    mov bp, sp
    mov bx, MONARCH + 8
    cmp byte [bp + 6], 0
    je .monarch
    mov bx, VASSAL + 8
.monarch:
    xor ax, ax
    mov [bx], ax
    mov [bx + 2], ax
    mov [bx + 4], ax
    mov [bx + 6], ax
    inc ax
    pop bp
    retf

%include "zy_codes.inc"         ; SYMBOL_CODES, SYMBOL_KEYS, TONE_KEYS (the room after it is free)

; --- 0704: the name entry (bp + 6: 0 the new monarch, 1 his officer) ------------------------------------
section entry start=0x704 vstart=0x704
    jmp name

section code start=0x356 vstart=0x356
; name's frame; its near helpers share it
%define NAMEP   bp - 2          ; the name's buffer
%define LEN     bp - 4          ; its characters
%define INI     bp - 8          ; the reading: bytes initial 0-21, medial 0-3, final 0-13, tone 0 (none), 1-5
%define MED     bp - 7
%define FIN     bp - 6
%define TONE    bp - 5
%define COUNT   bp - 10         ; its candidates (0: not listing)
%define SEL     bp - 12         ; the chosen one
%define HANDLE  bp - 14
%define SPAN    bp - 18         ; START[key], START[key + 1]
%define FNAME   bp - 32
%define CANDS   bp - 32 - 2 * MAX
FRAME equ 32 + 2 * MAX

name:
    push bp
    mov bp, sp
    sub sp, FRAME
    push si
    push di
    farcall WINDOW
    mov ax, L_MONARCH
    mov bx, MONARCH
    cmp byte [bp + 6], 0
    je .labels
    mov ax, L_VASSAL
    mov bx, VASSAL
.labels:
    mov [NAMEP], bx
    push ax
    mov ax, LABELS
    push ax
    farcall PRINTF
    add sp, 4
.again:                         ; no name
    mov word [LEN], 0
    mov cx, 6
    call clear_name
.fresh:                         ; no reading
    xor ax, ax
    mov [INI], ax
    mov [FIN], ax
    mov [COUNT], ax
    mov [SEL], ax
.draw:
    call draw
.key:
    farcall GETKEY
    cmp al, 'A'
    jb .lower
    cmp al, 'Z'
    ja .lower
    add al, 'a' - 'A'
.lower:
    mov di, SYMBOL_KEYS
    call find
    jne .tone
    cmp byte [TONE], 0          ; a symbol after the tone: a new reading
    je .place
    xor cx, cx
    mov [INI], cx
    mov [FIN], cx
    mov [COUNT], cx
.place:
    mov al, bl
    cmp bl, 21
    jae .medial
    inc al
    mov [INI], al
    jmp .draw
.medial:
    cmp bl, 24
    jae .final
    sub al, 20
    mov [MED], al
    jmp .draw
.final:
    sub al, 23
    mov [FIN], al
    jmp .draw
.tone:
    mov di, TONE_KEYS
    call find
    jne .other
    cmp word [COUNT], 0
    je .toned
    test bl, bl                 ; space takes a candidate
    jz .pick
.toned:
    call typed
    jz .key
    inc bx
    mov [TONE], bl
    call lookup
    jmp .draw
.other:
    cmp al, 0x0d
    je .return
    cmp al, 0x08
    je .back
    cmp al, 0x1b
    je .escape
    mov cx, [COUNT]
    jcxz .key
    mov bl, al
    mov ax, [SEL]
    sub bl, 0x1c
    cmp bl, 4
    jae .key
    mov bh, 0
    shl bx, 1
    jmp [cs:bx + .moves]
.moves:
    dw .right, .left, .up, .down
.right:
    inc ax
    cmp ax, cx
    jb .chosen
    xor ax, ax
    jmp .chosen
.left:
    dec ax
    jns .chosen
    mov ax, cx
    dec ax
    jmp .chosen
.up:
    and ax, -PAGE
    sub ax, PAGE
    jns .chosen
    mov ax, cx
    dec ax
    and ax, -PAGE
    jmp .chosen
.down:
    and ax, -PAGE
    add ax, PAGE
    cmp ax, cx
    jb .chosen
    xor ax, ax
.chosen:
    mov [SEL], ax
    jmp .draw
.return:
    cmp word [COUNT], 0
    jne .pick
    call typed
    jnz .key
    cmp word [LEN], 0
    je .key
    jmp .done
.back:
    cmp byte [TONE], 0          ; listing: the reading goes
    jne .fresh
    cmp byte [FIN], 0           ; else its last symbol: final, medial, initial
    je .no_final
    mov byte [FIN], 0
    jmp .draw
.no_final:
    cmp byte [MED], 0
    je .no_medial
    mov byte [MED], 0
    jmp .draw
.no_medial:
    cmp byte [INI], 0
    je .character
    mov byte [INI], 0
    jmp .draw
.character:
    cmp word [LEN], 0
    je .key
    dec word [LEN]
    mov cx, 2
    call clear_name
    jmp .draw
.escape:
    call typed
    jz .again
    jmp .fresh
.pick:
    mov si, [SEL]
    shl si, 1
    mov dx, [si + CANDS]
    mov bx, [LEN]
    mov si, bx
    shl si, 1
    add si, [NAMEP]
    mov [si], dh
    mov [si + 1], dl
    push dx
    mov ax, NAME_ROW
    push ax
    mov ax, bx
    shl ax, 1
    add ax, COLUMN
    push ax
    farcall LOCATE
    add sp, 4
    mov ax, GREEN
    push ax
    farcall PUTS
    pop ax
    push cs
    call PUT_CODE
    pop dx
    mov ax, WHITE
    push ax
    farcall PUTS
    add sp, 2
    inc word [LEN]
    cmp word [LEN], 3
    jae .done
    jmp .fresh
.done:
    mov si, [LEN]
    shl si, 1
    add si, [NAMEP]
    mov byte [si], 0
    mov ax, 1
    push ax
    push cs
    call LINE
    pop ax
    xor ax, ax
    push ax
    push cs
    call LINE
    pop ax
    push cs
    call CLEAR_ROW
    mov ax, THIS
    push ax
    farcall PUTS
    add sp, 2
    farcall YESNO
    or ax, ax
    jnz .end
    jmp .again
.end:
    pop di
    pop si
    mov sp, bp
    pop bp
    retf

; zf: no symbol typed
typed:
    mov cx, [INI]
    or cl, ch
    or cl, [FIN]
    ret

; cx columns of the name cleared, the name's length on
clear_name:
    xor ax, ax
    push ax
    mov ax, 16
    push ax
    push cx
    mov ax, NAME_ROW
    push ax
    mov ax, [LEN]
    shl ax, 1
    add ax, COLUMN
    push ax
    farcall FILL
    add sp, 10
    ret

; di = keys (ASCII, then the same keys under the kana lock, a byte each, after a count byte), al = a key:
; zf and bx = its place, else nz
find:
    push cs
    pop es
    mov cl, [cs:di]
    mov ch, 0
    inc di
    mov dx, cx
    shl cx, 1
    repne scasb
    jne .no
    mov bx, dx
    shl bx, 1
    sub bx, cx
    dec bx
    cmp bx, dx
    jb .yes
    sub bx, dx
.yes:
    cmp al, al
.no:
    ret

; the reading typed and the candidates' page
draw:
    mov ax, 1
    push ax
    push cs
    call LINE
    pop ax
    xor ax, ax
    push ax
    push cs
    call LINE
    pop ax
    mov ax, PROMPT
    push ax
    farcall PUTS
    pop ax
    mov ax, TOP
    push ax
    mov ax, COLUMN
    push ax
    farcall LOCATE
    add sp, 4
    mov ax, GREEN
    push ax
    farcall PUTS
    pop ax
    xor di, di                  ; columns printed
    mov bl, [INI]
    sub bl, 1
    jc .medial
    call symbol
.medial:
    mov bl, [MED]
    add bl, 20
    cmp bl, 20
    je .final
    call symbol
.final:
    mov bl, [FIN]
    add bl, 23
    cmp bl, 23
    je .tone
    call symbol
.tone:
    mov bl, [TONE]
    add bl, 37 - 2              ; ˊˇˋ˙ follow the symbols; the first tone has no mark
    cmp bl, 37
    jb .typed
    call symbol
.typed:
    mov ax, WHITE
    push ax
    farcall PUTS
    pop ax
    push cs
    call CLEAR_ROW
    mov si, [SEL]
    and si, -PAGE
.candidate:
    cmp si, [COUNT]
    jae .cursor
    mov ax, si
    and ax, PAGE - 1
    jnz .show
    cmp si, [SEL]
    jbe .show
    mov dx, MORE                ; the next page's first: more to come
    mov ax, PAGE
    call put_at
    jmp .cursor
.show:
    cmp si, [SEL]
    jne .plain
    mov dx, B_ON
    push dx
    farcall PUTS
    pop dx
.plain:
    mov bx, si
    shl si, 1
    mov dx, [si + CANDS]
    mov si, bx
    mov ax, si
    and ax, PAGE - 1
    call put_at
    mov ax, B_OFF
    push ax
    farcall PUTS
    pop ax
    inc si
    jmp .candidate
.cursor:
    mov ax, TOP
    push ax
    mov ax, di
    add ax, COLUMN
    push ax
    farcall LOCATE
    add sp, 4
    ret

; dx = a code, printed in place ax of the candidates' row
put_at:
    push dx
    mov cx, ax
    shl ax, 1
    add ax, cx
    add ax, COLUMN
    mov cx, ROW
    push cx
    push ax
    farcall LOCATE
    add sp, 4
    push cs
    call PUT_CODE
    pop dx
    ret

; bl = a symbol's place in SYMBOL_CODES: printed, two columns on
symbol:
    mov bh, 0
    shl bx, 1
    push word [cs:bx + SYMBOL_CODES]
    push cs
    call PUT_CODE
    pop ax
    add di, 2
    ret

section more start=0x707 vstart=0x707
; the reading's candidates into [CANDS], their number into [COUNT], from ZHUYIN.DAT
lookup:
    mov al, [INI]
    mov ah, 0
    shl ax, 1
    shl ax, 1
    add al, [MED]
    mov cl, 14
    mul cl
    add al, [FIN]
    adc ah, 0
    mov cx, 5
    mul cx
    add al, [TONE]
    adc ah, 0
    dec ax
    push ax
    xor ax, ax
    mov [COUNT], ax
    mov [SEL], ax
    mov word [FNAME], 'A:'
    mov word [FNAME + 2], 'ZH'
    mov word [FNAME + 4], 'UY'
    mov word [FNAME + 6], 'IN'
    mov word [FNAME + 8], '.D'
    mov word [FNAME + 10], 'AT'
    mov byte [FNAME + 12], 0
    push ax
    lea ax, [FNAME]
    push ax
    farcall OPEN
    add sp, 4
    pop cx
    cmp ax, -1
    je .none
    mov [HANDLE], ax
    shl cx, 1
    call seek
    mov cx, 4
    lea ax, [SPAN]
    call read
    mov cx, [SPAN + 2]
    sub cx, [SPAN]
    cmp cx, MAX
    jbe .fits
    mov cx, MAX
.fits:
    mov [COUNT], cx
    jcxz .close
    mov cx, [SPAN]
    shl cx, 1
    add cx, 2 * (KEYS + 1)
    call seek
    mov cx, [COUNT]
    shl cx, 1
    lea ax, [CANDS]
    call read
.close:
    push word [HANDLE]
    farcall CLOSE
    add sp, 2
.none:
    ret

seek:                           ; cx = offset
    xor ax, ax
    push ax
    push ax
    push cx
    push word [HANDLE]
    farcall SEEK
    add sp, 8
    ret

read:                           ; ax = buffer, cx = bytes
    push cx
    push ax
    push word [HANDLE]
    farcall READ
    add sp, 6
    ret
