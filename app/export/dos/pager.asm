; PAGER.COM - tiny text pager for FAG DOS exports (MS-DOS 2+, FreeDOS, DOSBox).
; Usage: PAGER FILE.TXT     Keys: Space/Enter/PgDn/N/Down = next page, B/PgUp/Up/P = previous, Home = first,
;                           Q/Esc = quit.   Build: nasm -f bin -o PAGER.COM pager.asm
        org 100h
LINES   equ 23
MAXPG   equ 4000

start:  mov si, 81h                 ; command tail -> ASCIIZ file name
.skip:  lodsb
        cmp al, ' '
        je .skip
        cmp al, 13
        je usage
        lea di, [si-1]
        mov dx, di
.find:  lodsb
        cmp al, ' '
        je .term
        cmp al, 13
        jne .find
.term:  mov byte [si-1], 0
        mov ax, 3D00h                ; open, read-only
        int 21h
        jc notfound
        mov [handle], ax
        xor ax, ax
        mov [page], ax
        mov [offs], ax               ; page 0 starts at 0
        mov [offs+2], ax
        mov word [npages], 1

show:   mov ax, 0003h                ; 80x25 text mode, clears the screen
        int 10h
        mov bx, [page]
        shl bx, 2
        mov dx, [offs+bx]
        mov cx, [offs+bx+2]
        mov [pos], dx
        mov [pos+2], cx
        mov bx, [handle]
        mov ax, 4200h                ; seek to the page start
        int 21h
        mov byte [eof], 0
        xor bp, bp                   ; lines shown
        mov byte [col], 0
.fill:  mov ah, 3Fh                  ; read a chunk
        mov bx, [handle]
        mov cx, 2048
        mov dx, buf
        int 21h
        jc .done
        or ax, ax
        jnz .have
        mov byte [eof], 1
        jmp .done
.have:  mov cx, ax
        mov si, buf
.chr:   lodsb
        add word [pos], 1
        adc word [pos+2], 0
        cmp al, 13
        je .next
        cmp al, 26                   ; ^Z end of file
        je .eofc
        cmp al, 10
        je .nl
        cmp al, 9
        jne .put
        mov al, ' '
.put:   push cx
        push si
        mov ah, 0Eh
        mov bx, 7
        int 10h
        pop si
        pop cx
        inc byte [col]
        cmp byte [col], 80
        jb .next
.nl:    mov byte [col], 0
        cmp al, 10
        jne .wrapped
        push cx
        push si
        mov ax, 0E0Dh
        mov bx, 7
        int 10h
        mov ax, 0E0Ah
        int 10h
        pop si
        pop cx
.wrapped:
        inc bp
        cmp bp, LINES
        jae .full
.next:  loop .chr
        jmp .fill
.eofc:  mov byte [eof], 1
        jmp .done
.full:  ; page full: peek whether anything remains
        dec cx
        jnz .done
        mov ah, 3Fh
        mov bx, [handle]
        mov cx, 1
        mov dx, buf
        int 21h
        or ax, ax
        jnz .done
        mov byte [eof], 1
.done:  mov bx, [page]               ; remember where the next page starts
        inc bx
        cmp bx, MAXPG
        jae status
        shl bx, 2
        mov ax, [pos]
        mov [offs+bx], ax
        mov ax, [pos+2]
        mov [offs+bx+2], ax
        mov ax, [page]
        inc ax
        cmp ax, [npages]
        jb status
        inc ax
        mov [npages], ax

status: mov ah, 2                    ; cursor to row 24
        xor bh, bh
        mov dx, 1800h
        int 10h
        mov ax, [page]
        inc ax
        call printnum
        mov dx, msg_more
        cmp byte [eof], 0
        je .m
        mov dx, msg_end
.m:     mov ah, 9
        int 21h
key:    xor ah, ah
        int 16h
        cmp al, 'q'
        je quit
        cmp al, 'Q'
        je quit
        cmp al, 27
        je quit
        cmp al, 'b'
        je prev
        cmp al, 'B'
        je prev
        cmp al, 'p'
        je prev
        cmp ah, 49h                  ; PgUp
        je prev
        cmp ah, 48h                  ; Up
        je prev
        cmp ah, 47h                  ; Home
        je first
        cmp al, ' '
        je next
        cmp al, 13
        je next
        cmp al, 'n'
        je next
        cmp ah, 51h                  ; PgDn
        je next
        cmp ah, 50h                  ; Down
        je next
        jmp key
next:   cmp byte [eof], 0
        jne key
        mov ax, [page]
        inc ax
        cmp ax, MAXPG-1
        jae key
        mov [page], ax
        jmp show
prev:   cmp word [page], 0
        je key
        dec word [page]
        jmp show
first:  mov word [page], 0
        jmp show
quit:   mov bx, [handle]
        mov ah, 3Eh
        int 21h
        mov ax, 0003h
        int 10h
        mov ax, 4C00h
        int 21h

printnum:                            ; print AX in decimal
        xor cx, cx
        mov bx, 10
.d:     xor dx, dx
        div bx
        push dx
        inc cx
        or ax, ax
        jnz .d
        push cx
        mov dx, msg_page
        mov ah, 9
        int 21h
        pop cx
.o:     pop dx
        add dl, '0'
        mov ah, 2
        int 21h
        loop .o
        ret

usage:  mov dx, msg_usage
        jmp err
notfound:
        mov dx, msg_nf
err:    mov ah, 9
        int 21h
        mov ax, 4C01h
        int 21h

msg_usage db 'Usage: PAGER file.txt', 13, 10, '$'
msg_nf    db 'File not found.', 13, 10, '$'
msg_page  db ' Page $'
msg_more  db '  -- Space/PgDn: next  B/PgUp: back  Q: quit --$'
msg_end   db '  -- (end)  B/PgUp: back  Home: first  Q: quit --$'

section .bss
handle  resw 1
page    resw 1
npages  resw 1
pos     resd 1
eof     resb 1
col     resb 1
buf     resb 2048
offs    resd MAXPG
