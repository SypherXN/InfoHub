//go:build windows

package collector

import (
	"fmt"
	"sync"
	"time"

	"github.com/go-ole/go-ole"
	"github.com/go-ole/go-ole/oleutil"
)

const wuCacheFor = 30 * time.Minute

type winUpdateSnapshot struct {
	pending int
	ok      bool
}

var wuCache struct {
	mu         sync.Mutex
	started    bool
	refreshing bool
	at         time.Time
	snap       winUpdateSnapshot
}

func pendingWindowsUpdates() (int, bool) {
	wuCache.mu.Lock()
	defer wuCache.mu.Unlock()
	if !wuCache.started {
		wuCache.started = true
		wuCache.refreshing = true
		go refreshWindowsUpdates()
	} else if !wuCache.refreshing {
		staleOK := wuCache.snap.ok && time.Since(wuCache.at) >= wuCacheFor
		retryFail := !wuCache.snap.ok && time.Since(wuCache.at) >= 5*time.Minute
		if staleOK || retryFail {
			wuCache.refreshing = true
			go refreshWindowsUpdates()
		}
	}
	if !wuCache.snap.ok {
		return 0, false
	}
	return wuCache.snap.pending, true
}

func refreshWindowsUpdates() {
	n, err := wuSearchOffline()
	wuCache.mu.Lock()
	defer wuCache.mu.Unlock()
	wuCache.refreshing = false
	wuCache.at = time.Now()
	if err != nil {
		return
	}
	wuCache.snap = winUpdateSnapshot{pending: n, ok: true}
}

func wuSearchOffline() (int, error) {
	err := ole.CoInitializeEx(0, ole.COINIT_MULTITHREADED)
	if err == nil {
		defer ole.CoUninitialize()
	} else if !oleSFalse(err) {
		return 0, err
	}

	unknown, err := oleutil.CreateObject("Microsoft.Update.Session")
	if err != nil {
		return 0, err
	}
	defer unknown.Release()
	session, err := unknown.QueryInterface(ole.IID_IDispatch)
	if err != nil {
		return 0, err
	}
	defer session.Release()
	_, _ = oleutil.PutProperty(session, "ClientApplicationID", "InfoHub Agent")

	sr, err := oleutil.CallMethod(session, "CreateUpdateSearcher")
	if err != nil {
		return 0, err
	}
	searcher := sr.ToIDispatch()
	defer searcher.Release()
	_, _ = oleutil.PutProperty(searcher, "Online", false)

	res, err := oleutil.CallMethod(searcher, "Search", "IsInstalled=0 and IsHidden=0 and Type='Software'")
	if err != nil {
		return 0, err
	}
	result := res.ToIDispatch()
	defer result.Release()

	upd, err := oleutil.GetProperty(result, "Updates")
	if err != nil {
		return 0, err
	}
	updates := upd.ToIDispatch()
	defer updates.Release()

	c, err := oleutil.GetProperty(updates, "Count")
	if err != nil {
		return 0, err
	}
	n, err := variantInt(c.Value())
	if err != nil {
		return 0, err
	}
	return n, nil
}

func variantInt(v any) (int, error) {
	switch t := v.(type) {
	case int:
		return t, nil
	case int8:
		return int(t), nil
	case int16:
		return int(t), nil
	case int32:
		return int(t), nil
	case int64:
		return int(t), nil
	case uint:
		return int(t), nil
	case uint8:
		return int(t), nil
	case uint16:
		return int(t), nil
	case uint32:
		return int(t), nil
	case uint64:
		return int(t), nil
	case float64:
		return int(t), nil
	default:
		return 0, fmt.Errorf("wu count type %T", v)
	}
}

func oleSFalse(err error) bool {
	oleErr, ok := err.(*ole.OleError)
	return ok && oleErr.Code() == 1 // S_FALSE: COM already initialized
}
