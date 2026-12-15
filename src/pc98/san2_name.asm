; San2 (PC-98 三國志Ⅱ) MAIN.EXE segment 0A47: 新君主作成's name entry with 注音選字 (tools/san2_zhuyin.py).
; Spike: the name entry lists the characters of ㄓㄤ (first tone) from ZHUYIN.DAT and takes the first.
[map all name.map]
cpu 8086

%assign RELOCS 0
%macro farcall 2                ; a far call into another segment: the build adds its relocation
    call %1:%2
..@RELOC_%[RELOCS]:          ; (..@: keeps the local labels around it local)
%assign RELOCS RELOCS+1
%endmacro

; the game's routines (cdecl, far)
%define LOCATE   0x1b4, 0x7e4   ; (column, y)
%define PUTS     0x1b4, 0xbc6   ; (text)
%define PRINTF   0x1b4, 0xbe8   ; (format, ...)
%define FILL     0x0000, 0x7a2  ; (column, y, columns, rows, colour)
%define GETKEY   0x274, 0x0ea   ; () -> al
%define WINDOW   0x2c8, 0x180   ; () clears the message window
%define OPEN     0x0000, 0x022  ; (name, mode) -> handle, -1
%define READ     0x0000, 0x04a  ; (handle, buffer, bytes)
%define SEEK     0x0000, 0x0b0  ; (handle, offset low, high, whence)
%define CLOSE    0x0000, 0x036  ; (handle)
; this segment's (near, ending in retf: push cs first)
CLEAR_ROW equ 0x2da             ; clears the candidates' row
PUT_CODE  equ 0x336             ; (code) prints a Shift-JIS character
; DS
MONARCH   equ 0x3de6            ; name buffers; the readings 8 bytes on
VASSAL    equ 0x3df6
LABELS    equ 0x749e            ; "\n\n  候選漢字 : \n\n  %s   : "
L_MONARCH equ 0x748e
L_VASSAL  equ 0x7496
ROW       equ 0x150             ; the candidates' row and the name's (y)
NAME_ROW  equ 0x170
COLUMN    equ 0x33

KEYS      equ 22 * 4 * 14 * 5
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

; --- 0704: the name entry --------------------------------------------------------------------------------
section entry start=0x704 vstart=0x704
    jmp name

section code start=0x356 vstart=0x356
; frame
%define COUNT   bp - 2          ; candidates found
%define HANDLE  bp - 4
%define SPAN    bp - 8          ; START[key], START[key + 1]
%define FNAME   bp - 24
%define CANDS   bp - 24 - 2 * MAX
FRAME equ 24 + 2 * MAX

name:
    push bp
    mov bp, sp
    sub sp, FRAME
    push si
    push di
    farcall WINDOW
    mov ax, L_MONARCH
    cmp byte [bp + 6], 0
    je .label
    mov ax, L_VASSAL
.label:
    push ax
    mov ax, LABELS
    push ax
    farcall PRINTF
    add sp, 4
    farcall GETKEY
    mov ax, ((15 * 4 + 0) * 14 + 11) * 5 + 0      ; ㄓㄤ, first tone
    call lookup
    push cs
    call CLEAR_ROW
    xor si, si
.show:
    cmp si, [COUNT]
    jae .shown
    cmp si, 8
    jae .shown
    mov ax, ROW
    push ax
    mov ax, si
    mov cx, ax
    shl ax, 1
    add ax, cx
    add ax, COLUMN
    push ax
    farcall LOCATE
    add sp, 4
    mov di, si
    shl di, 1
    push word [di + CANDS]
    push cs
    call PUT_CODE
    add sp, 2
    inc si
    jmp .show
.shown:
    farcall GETKEY
    mov bx, MONARCH
    cmp byte [bp + 6], 0
    je .buffer
    mov bx, VASSAL
.buffer:
    mov byte [bx], 0
    cmp word [COUNT], 0
    je .done
    mov ax, [CANDS]
    mov [bx], ah
    mov [bx + 1], al
    mov byte [bx + 2], 0
.done:
    pop di
    pop si
    mov sp, bp
    pop bp
    retf

; ax = key: [COUNT] candidates into [CANDS], from ZHUYIN.DAT
lookup:
    push ax
    mov word [COUNT], 0
    mov word [FNAME], 'A:'
    mov word [FNAME + 2], 'ZH'
    mov word [FNAME + 4], 'UY'
    mov word [FNAME + 6], 'IN'
    mov word [FNAME + 8], '.D'
    mov word [FNAME + 10], 'AT'
    mov byte [FNAME + 12], 0
    xor ax, ax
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
