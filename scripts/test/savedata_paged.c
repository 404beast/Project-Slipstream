/* A save read into, and written from, memory the title pages itself
 * (savedata_paged.py).
 *
 * GT6 hands cellSaveData a 16 MB buffer at 0x6xxxxxxx whose pages are absent
 * until something touches them. fread into such a page fails with an access
 * error, and the title called its own save corrupt. Uses the production
 * cellSaveData.c and vm_paged.h; /DBEFORE_FIX passes the buffer straight to the
 * CRT, as the runtime did. */
#include "runtime/memory/vm_paged.h"
#ifdef BEFORE_FIX
#define vm_paged_fread(b, a, n, f)  fread((b) + (a), 1, (n), (f))
#define vm_paged_fwrite(b, a, n, f) fwrite((b) + (a), 1, (n), (f))
#endif
#include "cellSaveData.c"

#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

uint8_t* vm_base;
uint32_t ppu_vm_size = 0xFFFFFFFFu;
ps3_guest_caller_fn g_ps3_guest_caller;
void pad_milestone_mark(const char* name) { (void)name; }
int g_resv_store_active;
uint32_t g_ww_lo, g_ww_hi;
void ps3_ww_report_inline(uint32_t a, uint64_t v, int w) { (void)a; (void)v; (void)w; }
int spu_coh_is_reserved(uint32_t a) { (void)a; return 0; }
void spu_lockline_lock(void) { }
void spu_lockline_unlock(void) { }
void spu_coh_notify_write(uint32_t a) { (void)a; }
void ppu_resv_break_store(uint64_t a) { (void)a; }
void ps3_hle_register_ctx(uint32_t nid, const char* name, void (*fn)(ppu_context*)) { (void)nid; (void)name; (void)fn; }

#define BUF   0x61000000u
#define SIZE  0x01000000u          /* what GT6 asks for, whatever the file holds */
#define UNITS (SIZE / VM_PAGED_UNIT)

static HANDLE section[UNITS];
static int present[UNITS], faults;

/* The title's pager: brings in the page that was touched. */
static LONG CALLBACK pager(EXCEPTION_POINTERS* ep)
{
    const EXCEPTION_RECORD* r = ep->ExceptionRecord;
    if (r->ExceptionCode != EXCEPTION_ACCESS_VIOLATION) return EXCEPTION_CONTINUE_SEARCH;
    const uintptr_t off = (uintptr_t)r->ExceptionInformation[1] - (uintptr_t)(vm_base + BUF);
    if (off >= SIZE) return EXCEPTION_CONTINUE_SEARCH;
    const uint32_t u = (uint32_t)(off / VM_PAGED_UNIT);
    if (present[u] || !vm_paged_map(vm_base, BUF + u * VM_PAGED_UNIT, VM_PAGED_UNIT, section[u])) return EXCEPTION_CONTINUE_SEARCH;
    present[u] = 1; faults++;
    return EXCEPTION_CONTINUE_EXECUTION;
}

static void page_out_all(void)
{
    for (uint32_t u = 0; u < UNITS; u++)
        if (present[u]) { vm_paged_unmap(vm_base, BUF + u * VM_PAGED_UNIT, VM_PAGED_UNIT); present[u] = 0; }
    faults = 0;
}

static uint8_t want(uint32_t i, uint32_t seed) { return (uint8_t)(i * 131u + (i >> 16) + seed); }

static void round_trip(const char* dir, uint32_t size, uint32_t seed)
{
    CellSaveDataFileSet set;
    memset(&set, 0, sizeof(set));
    set.fileOperation = CELL_SAVEDATA_FILEOP_WRITE;
    set.fileType = CELL_SAVEDATA_FILETYPE_NORMALFILE;
    set.fileName = (char*)"GAME.0";
    set.fileSize = set.fileBufSize = size;
    set.fileBuf = vm_base + BUF;
    for (uint32_t i = 0; i < size; i++) vm_base[BUF + i] = want(i, seed);
    page_out_all();
    static SavedataStage in_place;   /* off: no staging, the file itself */
    s32 rc = process_file_op(dir, &set, &in_place);
    printf("write %8u bytes: %d, %d pages brought in\n", size, rc, faults);
    CHECK(rc == (s32)size);

    for (uint32_t i = 0; i < size; i++) vm_base[BUF + i] = 0;
    vm_base[BUF + size] = 0xEE;
    page_out_all();
    set.fileOperation = CELL_SAVEDATA_FILEOP_READ;
    set.fileSize = set.fileBufSize = SIZE;
    rc = process_file_op(dir, &set, &in_place);
    const int in = faults;
    printf("read  %8u bytes: %d, %d pages brought in\n", size, rc, in);
    CHECK(rc == (s32)size);
    CHECK(in == (int)((size + VM_PAGED_UNIT - 1) / VM_PAGED_UNIT));   /* only what the file fills */
    for (uint32_t i = 0; i < size; i++) CHECK(vm_base[BUF + i] == want(i, seed));
    CHECK(vm_base[BUF + size] == 0xEE);
    page_out_all();
}

int main(int argc, char** argv)
{
    CHECK(argc == 2);
    uint8_t* p = (uint8_t*)VirtualAlloc(NULL, (SIZE_T)2 << 32, MEM_RESERVE, PAGE_NOACCESS);
    uint8_t* at = (uint8_t*)(((uintptr_t)p + 0xFFFFFFFFull) & ~(uintptr_t)0xFFFFFFFFull);
    VirtualFree(p, 0, MEM_RELEASE);
    CHECK(vm_paged_reserve(at, 1u << 6, 0));
    vm_base = at;
    for (uint32_t u = 0; u < UNITS; u++)
        CHECK(section[u] = CreateFileMappingW(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, VM_PAGED_UNIT, NULL));
    AddVectoredExceptionHandler(1, pager);
    CreateDirectoryA(argv[1], NULL);
    round_trip(argv[1], 304, 1);             /* GT6's first file */
    round_trip(argv[1], 23088, 2);           /* its largest so far */
    round_trip(argv[1], 0x00345678, 3);      /* over several copies */
    printf("PASS\n");
    return 0;
}
