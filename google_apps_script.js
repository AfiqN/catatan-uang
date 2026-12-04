/**
 * Google Apps Script Webhook untuk Catatan Uang WhatsApp Bot v2.8
 * Mendukung:
 * 1. CREATE : Menambah 1 atau banyak transaksi sekaligus ke baris kosong pertama (batch 1 request)
 * 2. UPDATE : Merevisi transaksi pada baris target
 * 3. DELETE : Menghapus 1 atau banyak transaksi pada baris target
 * 4. REPORT : Mengambil ringkasan harian & laporan anggaran bulanan (+ rincian item jika filter kategori)
 * 5. INCOME : Mencatat pemasukan/gaji bulanan ke tab Anggaran (kolom D baris 55-66)
 * 6. SEARCH : Mencari histori/breakdown transaksi berdasarkan rentang tanggal (start_date/end_date), kategori, atau kata kunci
 *
 * Changelog v2.8:
 * - Menambahkan sanitasi anti Spreadsheet Formula Injection (sanitizeCell).
 * - Menambahkan verifikasi shared secret opsional via Script Properties (WEBHOOK_SECRET).
 * - Menyertakan fungsi setupSpreadsheet() sekali klik untuk inisialisasi Google Sheets kosong.
 */

function normalizeDateStr(val, timeZone) {
  if (!val) return "";
  var tz = timeZone || "Asia/Jakarta";
  if (val instanceof Date) {
    return Utilities.formatDate(val, tz, "yyyy-MM-dd");
  }
  var s = String(val).trim();
  // Jika format YYYY-MM-DD
  var matchIso = s.match(/\b(\d{4}-\d{2}-\d{2})\b/);
  if (matchIso) return matchIso[1];
  
  // Parse dengan Date()
  var d = new Date(s);
  if (!isNaN(d.getTime())) {
    return Utilities.formatDate(d, tz, "yyyy-MM-dd");
  }
  return s;
}

function parseAmount(val) {
  if (typeof val === "number") return val;
  if (!val) return 0;
  var clean = String(val).replace(/[^0-9]/g, "");
  return Number(clean) || 0;
}

/**
 * Mencegah Spreadsheet Formula Injection (=, +, -, @, tab, CR).
 */
function sanitizeCell(val) {
  if (val === null || val === undefined) return "";
  var s = String(val);
  var trimmed = s.replace(/^\s+/, "");
  if (trimmed.length > 0 && /^[=+\-@\t\r]/.test(trimmed)) {
    return "'" + s;
  }
  return s;
}

/**
 * Verifikasi shared secret dari Script Properties (Project Settings -> Script Properties -> WEBHOOK_SECRET).
 * Jika WEBHOOK_SECRET tidak diset di Script Properties, verifikasi dilewati (mode kompatibilitas awal).
 */
function isWebhookAuthorized(data) {
  var expected = PropertiesService.getScriptProperties().getProperty("WEBHOOK_SECRET");
  if (!expected) return true;
  return data && typeof data.secret === "string" && data.secret === expected;
}

function doPost(e) {
  try {
    var data = JSON.parse(e.postData.contents);
    if (!isWebhookAuthorized(data)) {
      return ContentService.createTextOutput(JSON.stringify({
        status: "error",
        message: "Unauthorized webhook request."
      })).setMimeType(ContentService.MimeType.JSON);
    }

    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var sheet = ss.getSheetByName("Transaksi");
    var action = (data.action || "CREATE").toUpperCase();
    
    // ==========================================
    // 1. CREATE: Tambah Transaksi (Single / Multi)
    // ==========================================
    if (action === "CREATE") {
      var items = data.items || [data];
      var colA = sheet.getRange("A:A").getValues();
      var startRow = 6;
      for (var i = 5; i < colA.length; i++) {
        if (!colA[i][0] || colA[i][0] === "") {
          startRow = i + 1;
          break;
        }
      }
      
      var rows = [];
      var assignedRows = [];
      for (var k = 0; k < items.length; k++) {
        var itm = items[k];
        var r = [
          itm.timestamp || Utilities.formatDate(new Date(), "Asia/Jakarta", "yyyy-MM-dd HH:mm:ss"),
          itm.date || Utilities.formatDate(new Date(), "Asia/Jakarta", "yyyy-MM-dd"),
          sanitizeCell(itm.item || "-"),
          sanitizeCell(itm.category || "Lain-lain"),
          parseAmount(itm.amount),
          sanitizeCell(itm.notes || ""),
          sanitizeCell(itm.raw_text || data.raw_text || ""),
          sanitizeCell(itm.sender || data.sender || "")
        ];
        rows.push(r);
        assignedRows.push(startRow + k);
      }
      
      sheet.getRange(startRow, 1, rows.length, 8).setValues(rows);
      
      return ContentService.createTextOutput(JSON.stringify({
        status: "success",
        action: "CREATE",
        rows: assignedRows,
        row: assignedRows[0]
      })).setMimeType(ContentService.MimeType.JSON);
    }
    
    // ==========================================
    // 2. UPDATE: Revisi Transaksi pada Baris Target
    // ==========================================
    else if (action === "UPDATE") {
      var targetRow = Number(data.target_row);
      if (!targetRow || targetRow < 6) {
        return ContentService.createTextOutput(JSON.stringify({
          status: "error",
          message: "Target row (" + targetRow + ") tidak valid."
        })).setMimeType(ContentService.MimeType.JSON);
      }
      
      var currentValues = sheet.getRange(targetRow, 1, 1, 8).getValues()[0];
      var newAmount = (data.amount !== undefined && data.amount > 0) ? parseAmount(data.amount) : currentValues[4];
      
      var updatedRow = [
        data.timestamp || currentValues[0],
        data.date || currentValues[1],
        (data.item !== undefined && data.item !== "") ? sanitizeCell(data.item) : currentValues[2],
        (data.category !== undefined && data.category !== "") ? sanitizeCell(data.category) : currentValues[3],
        newAmount,
        data.notes !== undefined ? sanitizeCell(data.notes) : currentValues[5],
        data.raw_text ? sanitizeCell(data.raw_text) : currentValues[6],
        data.sender ? sanitizeCell(data.sender) : currentValues[7]
      ];
      
      sheet.getRange(targetRow, 1, 1, 8).setValues([updatedRow]);
      
      return ContentService.createTextOutput(JSON.stringify({
        status: "success",
        action: "UPDATE",
        row: targetRow
      })).setMimeType(ContentService.MimeType.JSON);
    }
    
    // ==========================================
    // 3. DELETE: Hapus 1 atau Banyak Baris
    // ==========================================
    else if (action === "DELETE") {
      var targetRows = data.target_rows || (data.target_row ? [Number(data.target_row)] : []);
      if (!targetRows.length) {
        return ContentService.createTextOutput(JSON.stringify({
          status: "error",
          message: "Target row tidak ditemukan."
        })).setMimeType(ContentService.MimeType.JSON);
      }
      
      targetRows.sort(function(a, b) { return b - a; });
      
      for (var t = 0; t < targetRows.length; t++) {
        var tRow = targetRows[t];
        if (tRow < 6) continue;
        
        var colA = sheet.getRange("A:A").getValues();
        var lastRow = 5;
        for (var i = 5; i < colA.length; i++) {
          if (colA[i][0] && colA[i][0] !== "") {
            lastRow = i + 1;
          } else {
            break;
          }
        }
        
        if (tRow <= lastRow) {
          if (tRow < lastRow) {
            var numRowsToShift = lastRow - tRow;
            var belowValues = sheet.getRange(tRow + 1, 1, numRowsToShift, 8).getValues();
            sheet.getRange(tRow, 1, numRowsToShift, 8).setValues(belowValues);
          }
          sheet.getRange(lastRow, 1, 1, 8).clearContent();
        }
      }
      
      return ContentService.createTextOutput(JSON.stringify({
        status: "success",
        action: "DELETE",
        rows: targetRows
      })).setMimeType(ContentService.MimeType.JSON);
    }
    
    // ==========================================
    // 4. REPORT: Ringkasan Harian / Bulanan
    // ==========================================
    else if (action === "REPORT") {
      var period = (data.period || "today").toLowerCase();
      var filterCat = data.category ? String(data.category).toLowerCase().trim() : null;
      var ssTz = ss.getSpreadsheetTimeZone() || "Asia/Jakarta";
      var todayStr = Utilities.formatDate(new Date(), ssTz, "yyyy-MM-dd");
      
      // A. Laporan Harian
      if (period === "today" || period === "yesterday" || period === "date") {
        var queryDate = todayStr;
        if (data.target_date) {
          queryDate = data.target_date;
        } else if (period === "yesterday") {
          var yDate = new Date();
          yDate.setDate(yDate.getDate() - 1);
          queryDate = Utilities.formatDate(yDate, ssTz, "yyyy-MM-dd");
        }
        
        var lastRow = sheet.getLastRow();
        var totalAmount = 0;
        var categoryMap = {};
        var txList = [];
        
        if (lastRow >= 6) {
          var colData = sheet.getRange("A6:I" + lastRow).getValues();
          for (var i = 0; i < colData.length; i++) {
            var row = colData[i];
            // Lewati baris kosong
            if (!row[0] && !row[1] && !row[2]) continue;
            
            var dateColB = normalizeDateStr(row[1], ssTz);
            var dateColA = normalizeDateStr(row[0], ssTz);
            
            // Prioritaskan Kolom B (Tanggal Transaksi). Hanya fallback ke Kolom A jika Kolom B kosong.
            var txDate = dateColB ? dateColB : dateColA;
            
            if (txDate === queryDate) {
              var itm = row[2] || "-";
              var cat = row[3] || "Lain-lain";
              var amt = parseAmount(row[4]);
              
              if (filterCat && cat.toLowerCase().indexOf(filterCat) === -1) {
                continue;
              }
              
              totalAmount += amt;
              categoryMap[cat] = (categoryMap[cat] || 0) + amt;
              txList.push({
                item: itm,
                amount: amt,
                category: cat
              });
            }
          }
        }
        
        return ContentService.createTextOutput(JSON.stringify({
          status: "success",
          action: "REPORT",
          report_type: "daily",
          query_date: queryDate,
          total_amount: totalAmount,
          count: txList.length,
          categories: categoryMap,
          transactions: txList
        })).setMimeType(ContentService.MimeType.JSON);
      }
      
      // B. Laporan Bulanan & Sisa Anggaran
      else if (period === "this_month" || period === "month" || period === "budget") {
        var anggaranSheet = ss.getSheetByName("Anggaran");
        var ringkasanSheet = ss.getSheetByName("Ringkasan");
        var monthNamesId = ["Januari","Februari","Maret","April","Mei","Juni","Juli","Agustus","September","Oktober","November","Desember"];

        var activeMonthVal = ringkasanSheet ? ringkasanSheet.getRange("C4").getValue() : "";
        var activeMonthText = "Bulan Ini";
        var activeMonthPrefix = Utilities.formatDate(new Date(), ssTz, "yyyy-MM");
        if (activeMonthVal instanceof Date) {
          activeMonthText = Utilities.formatDate(activeMonthVal, "Asia/Jakarta", "MMMM yyyy");
          activeMonthPrefix = Utilities.formatDate(activeMonthVal, "Asia/Jakarta", "yyyy-MM");
        }

        var reqMonth = (data.target_month && /^\d{4}-(0[1-9]|1[0-2])$/.test(String(data.target_month).trim()))
          ? String(data.target_month).trim()
          : null;
        var effectivePrefix = reqMonth || activeMonthPrefix;
        var categoriesData = [];
        var catTxList = [];
        var totalBudget = 0;
        var totalActual = 0;
        var totalRemaining = 0;
        var totalPercent = 0;
        var actualIncome = 0;
        var planIncome = 0;
        var targetTabungan = 0;
        var monthlySurplus = null;
        var evalText = "";
        var effectiveMonthText = activeMonthText;

        if (!reqMonth || reqMonth === activeMonthPrefix) {
          var catValues = anggaranSheet.getRange("B11:H18").getValues();
          for (var c = 0; c < catValues.length; c++) {
            var cRow = catValues[c];
            var cName = String(cRow[0]);
            var cBudget = parseAmount(cRow[1]);
            var cActual = parseAmount(cRow[2]);
            var cRemaining = (typeof cRow[3] === "number") ? cRow[3] : (cBudget - cActual);
            var cPercent = (typeof cRow[4] === "number") ? Math.round(cRow[4] * 100) : (cBudget > 0 ? Math.round((cActual / cBudget) * 100) : 0);
            var cStatus = String(cRow[6] || "");

            if (filterCat && cName.toLowerCase().indexOf(filterCat) === -1) {
              continue;
            }

            categoriesData.push({
              category: cName,
              budget: cBudget,
              actual: cActual,
              remaining: cRemaining,
              percent: cPercent,
              status: cStatus
            });
          }

          totalBudget = parseAmount(anggaranSheet.getRange("C20").getValue());
          totalActual = parseAmount(anggaranSheet.getRange("D20").getValue());
          totalRemaining = parseAmount(anggaranSheet.getRange("E20").getValue()) || (totalBudget - totalActual);
          totalPercent = totalBudget > 0 ? Math.round((totalActual / totalBudget) * 100) : 0;

          actualIncome = parseAmount(anggaranSheet.getRange("E5").getValue());
          planIncome = parseAmount(anggaranSheet.getRange("C5").getValue());
          targetTabungan = parseAmount(anggaranSheet.getRange("G5").getValue());
          monthlySurplus = actualIncome > 0 ? (actualIncome - totalActual) : null;
          evalText = ringkasanSheet ? ringkasanSheet.getRange("B11").getValue() : "";
        } else {
          // Hitung langsung dari tab Transaksi + tabel Anggaran B55:E66 untuk bulan target
          var partsM = effectivePrefix.split("-");
          var tgtYear = Number(partsM[0]);
          var tgtMonthIdx = Number(partsM[1]) - 1;
          effectiveMonthText = monthNamesId[tgtMonthIdx] + " " + tgtYear;

          var actualByCat = {};
          var txLastRowM = sheet.getLastRow();
          if (txLastRowM >= 6) {
            var txDataM = sheet.getRange("A6:H" + txLastRowM).getValues();
            for (var tm = txDataM.length - 1; tm >= 0; tm--) {
              var mRow = txDataM[tm];
              if (!mRow[0] && !mRow[1] && !mRow[2]) continue;
              var mdB = normalizeDateStr(mRow[1], ssTz);
              var mdA = normalizeDateStr(mRow[0], ssTz);
              var mtDate = mdB ? mdB : mdA;
              if (mtDate && mtDate.indexOf(effectivePrefix) === 0) {
                var mtCat = String(mRow[3] || "Lain-lain");
                var mtAmt = parseAmount(mRow[4]);
                actualByCat[mtCat] = (actualByCat[mtCat] || 0) + mtAmt;
                if (filterCat && mtCat.toLowerCase().indexOf(filterCat) !== -1) {
                  catTxList.push({
                    row: 6 + tm,
                    date: mtDate,
                    item: String(mRow[2] || "-"),
                    category: mtCat,
                    amount: mtAmt,
                    notes: String(mRow[5] || "")
                  });
                }
              }
            }
          }

          var budgetRows = anggaranSheet.getRange("B11:C18").getValues();
          for (var bc = 0; bc < budgetRows.length; bc++) {
            var bName = String(budgetRows[bc][0] || "");
            if (!bName) continue;
            var bBudget = parseAmount(budgetRows[bc][1]);
            var bActual = actualByCat[bName] || 0;
            if (filterCat && bName.toLowerCase().indexOf(filterCat) === -1) {
              continue;
            }
            categoriesData.push({
              category: bName,
              budget: bBudget,
              actual: bActual,
              remaining: bBudget - bActual,
              percent: bBudget > 0 ? Math.round((bActual / bBudget) * 100) : 0,
              status: ""
            });
            totalBudget += bBudget;
            totalActual += bActual;
          }
          totalRemaining = totalBudget - totalActual;
          totalPercent = totalBudget > 0 ? Math.round((totalActual / totalBudget) * 100) : 0;

          var incRows = anggaranSheet.getRange("B55:E66").getValues();
          for (var ir = 0; ir < incRows.length; ir++) {
            var mVal = incRows[ir][0];
            if (mVal) {
              var md = (mVal instanceof Date) ? mVal : new Date(mVal);
              if (!isNaN(md.getTime()) && Utilities.formatDate(md, ssTz, "yyyy-MM") === effectivePrefix) {
                planIncome = parseAmount(incRows[ir][1]);
                actualIncome = parseAmount(incRows[ir][2]);
                targetTabungan = parseAmount(incRows[ir][3]);
                break;
              }
            }
          }
          monthlySurplus = actualIncome > 0 ? (actualIncome - totalActual) : null;
          evalText = "Dihitung dari catatan transaksi " + effectiveMonthText + ".";
        }

        // Jika filter kategori diberikan saat membaca tab aktif, sertakan juga daftar item transaksinya
        if (filterCat && (!reqMonth || reqMonth === activeMonthPrefix)) {
          var txLastRow = sheet.getLastRow();
          if (txLastRow >= 6) {
            var txData = sheet.getRange("A6:H" + txLastRow).getValues();
            for (var ti = txData.length - 1; ti >= 0; ti--) {
              var tRow = txData[ti];
              if (!tRow[0] && !tRow[1] && !tRow[2]) continue;
              var dB = normalizeDateStr(tRow[1], ssTz);
              var dA = normalizeDateStr(tRow[0], ssTz);
              var tDate = dB ? dB : dA;
              var tCat = String(tRow[3] || "");
              if (tDate && tDate.indexOf(effectivePrefix) === 0 && tCat.toLowerCase().indexOf(filterCat) !== -1) {
                catTxList.push({
                  row: 6 + ti,
                  date: tDate,
                  item: String(tRow[2] || "-"),
                  category: tCat,
                  amount: parseAmount(tRow[4]),
                  notes: String(tRow[5] || "")
                });
              }
            }
          }
        }
        
        return ContentService.createTextOutput(JSON.stringify({
          status: "success",
          action: "REPORT",
          report_type: "monthly",
          month_prefix: effectivePrefix,
          month_name: effectiveMonthText,
          total_budget: totalBudget,
          total_actual: totalActual,
          total_remaining: totalRemaining,
          total_percent: totalPercent,
          actual_income: actualIncome,
          plan_income: planIncome,
          target_tabungan: targetTabungan,
          surplus: monthlySurplus,
          evaluation: String(evalText || ""),
          categories: categoriesData,
          transactions: catTxList
        })).setMimeType(ContentService.MimeType.JSON);
      }
    }
    
    // ==========================================
    // 5. INCOME: Catat Pemasukan / Gaji Bulanan (Opsi 1)
    // ==========================================
    else if (action === "INCOME") {
      var anggaranSheet = ss.getSheetByName("Anggaran");
      if (!anggaranSheet) {
        return ContentService.createTextOutput(JSON.stringify({
          status: "error",
          message: "Sheet Anggaran tidak ditemukan."
        })).setMimeType(ContentService.MimeType.JSON);
      }
      
      var targetDate = data.date ? new Date(data.date) : new Date();
      if (isNaN(targetDate.getTime())) {
        targetDate = new Date();
      }
      
      var targetYear = targetDate.getFullYear();
      var targetMonth = targetDate.getMonth(); // 0 = Jan, 10 = Nov
      
      // Cari baris bulan di B55:B66
      var monthVals = anggaranSheet.getRange("B55:B66").getValues();
      var targetRow = 55 + targetMonth; // default fallback 55 + bulan (Nov -> baris 65)
      
      for (var i = 0; i < monthVals.length; i++) {
        var rowVal = monthVals[i][0];
        if (rowVal) {
          var d = new Date(rowVal);
          if (!isNaN(d.getTime())) {
            if (d.getFullYear() === targetYear && d.getMonth() === targetMonth) {
              targetRow = 55 + i;
              break;
            }
          }
        }
      }
      
      var currentVal = parseAmount(anggaranSheet.getRange(targetRow, 4).getValue());
      var inputAmt = parseAmount(data.amount);
      var finalIncome = inputAmt;
      
      // Jika mode 'add' atau ada flag tambah
      if (data.mode === "add") {
        finalIncome = currentVal + inputAmt;
      }
      
      // Tulis ke Kolom D (Pemasukan aktual) pada baris target
      anggaranSheet.getRange(targetRow, 4).setValue(finalIncome);
      SpreadsheetApp.flush();
      
      var monthName = Utilities.formatDate(targetDate, "Asia/Jakarta", "MMMM yyyy");
      var planIncome = parseAmount(anggaranSheet.getRange(targetRow, 3).getValue());
      var targetTabungan = parseAmount(anggaranSheet.getRange(targetRow, 5).getValue());
      var totalActualExpense = parseAmount(anggaranSheet.getRange("D20").getValue());
      var totalBudgetExpense = parseAmount(anggaranSheet.getRange("C20").getValue());
      var surplus = finalIncome - totalActualExpense;
      var tabunganDiff = surplus - targetTabungan;
      
      return ContentService.createTextOutput(JSON.stringify({
        status: "success",
        action: "INCOME",
        month: monthName,
        row: targetRow,
        amount: finalIncome,
        added_amount: (data.mode === "add") ? inputAmt : null,
        plan_income: planIncome,
        total_expense: totalActualExpense,
        total_budget: totalBudgetExpense,
        target_tabungan: targetTabungan,
        surplus: surplus,
        tabungan_diff: tabunganDiff
      })).setMimeType(ContentService.MimeType.JSON);
    }
    
    // ==========================================
    // 6. SEARCH / QUERY: Cari Histori & Breakdown Transaksi
    // ==========================================
    else if (action === "SEARCH" || action === "QUERY") {
      var query = data.query ? String(data.query).toLowerCase().trim() : "";
      var targetDate = data.target_date ? String(data.target_date).trim() : null;
      var startDate = data.start_date ? String(data.start_date).trim() : targetDate;
      var endDate = data.end_date ? String(data.end_date).trim() : targetDate;
      var filterCat = data.category ? String(data.category).toLowerCase().trim() : null;
      var limit = Number(data.limit) || 50;
      
      var lastRow = sheet.getLastRow();
      var results = [];
      var totalMatchedAmount = 0;
      var totalMatchedCount = 0;
      
      if (lastRow >= 6) {
        var colData = sheet.getRange("A6:H" + lastRow).getValues();
        var ssTz = ss.getSpreadsheetTimeZone() || "Asia/Jakarta";
        
        // Loop dari baris paling baru (bawah) ke paling lama (atas)
        for (var i = colData.length - 1; i >= 0; i--) {
          var row = colData[i];
          if (!row[0] && !row[1] && !row[2]) continue;
          
          var dateColB = normalizeDateStr(row[1], ssTz);
          var dateColA = normalizeDateStr(row[0], ssTz);
          var txDate = dateColB ? dateColB : dateColA;
          
          var itm = String(row[2] || "");
          var cat = String(row[3] || "");
          var amt = parseAmount(row[4]);
          var notes = String(row[5] || "");
          var raw = String(row[6] || "");
          
          // Filter rentang tanggal (ISO YYYY-MM-DD)
          if (startDate && (!txDate || txDate < startDate)) {
            continue;
          }
          if (endDate && (!txDate || txDate > endDate)) {
            continue;
          }
          
          // Filter kategori jika ada
          if (filterCat && cat.toLowerCase().indexOf(filterCat) === -1) {
            continue;
          }
          
          // Filter kata kunci pencarian (hanya pada item, kategori, dan catatan agar pesan multi-item di raw_text tidak mencemari item lain)
          if (query) {
            var combinedText = (itm + " " + cat + " " + notes).toLowerCase();
            var stopWords = ["kapan", "terakhir", "saya", "beli", "ada", "pernah", "catatan", "riwayat", "berapa", "kali", "isi", "pengeluaran", "transaksi", "ya", "sih", "kah", "dong", "aja", "apa", "saja", "breakdown", "list", "rincian", "detail"];
            var rawWords = query.split(/\s+/);
            var searchTerms = [];
            for (var w = 0; w < rawWords.length; w++) {
              var word = rawWords[w].trim();
              if (word && stopWords.indexOf(word) === -1 && word.length > 1) {
                searchTerms.push(word);
              }
            }
            if (searchTerms.length === 0) {
              searchTerms = [query];
            }
            
            var isMatched = true;
            for (var t = 0; t < searchTerms.length; t++) {
              if (combinedText.indexOf(searchTerms[t]) === -1) {
                isMatched = false;
                break;
              }
            }
            if (!isMatched) {
              continue;
            }
          }
          
          totalMatchedAmount += amt;
          totalMatchedCount += 1;
          if (results.length < limit) {
            results.push({
              row: 6 + i,
              date: txDate,
              item: itm,
              category: cat,
              amount: amt,
              notes: notes,
              raw_text: raw
            });
          }
        }
      }
      
      return ContentService.createTextOutput(JSON.stringify({
        status: "success",
        action: "SEARCH",
        query: query,
        target_date: targetDate,
        start_date: startDate,
        end_date: endDate,
        category: data.category || null,
        count: results.length,
        total_count: totalMatchedCount,
        total_amount: totalMatchedAmount,
        transactions: results
      })).setMimeType(ContentService.MimeType.JSON);
    }
    
    return ContentService.createTextOutput(JSON.stringify({
      status: "error",
      message: "Aksi tidak dikenali: " + action
    })).setMimeType(ContentService.MimeType.JSON);
    
  } catch (err) {
    return ContentService.createTextOutput(JSON.stringify({
      status: "error",
      message: err.toString()
    })).setMimeType(ContentService.MimeType.JSON);
  }
}

function doGet(e) {
  return ContentService.createTextOutput("Google Sheets Webhook Aktif (Catatan Uang v2.8 Security Hardened - Multi-Transaksi, Laporan, Pemasukan & Breakdown Rentang Tanggal)!");
}

/**
 * Jalankan fungsi ini SEKALI di editor Apps Script (Run -> setupSpreadsheet)
 * pada Google Sheets kosong untuk otomatis membuat 3 sheet standar:
 * - Transaksi
 * - Anggaran (isi kategori, budget, dan target tabungan Anda sendiri setelah dibuat)
 * - Ringkasan
 *
 * Aman dijalankan ulang: tidak akan menimpa sheet yang sudah ada.
 */
function setupSpreadsheet() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var tz = ss.getSpreadsheetTimeZone() || "Asia/Jakarta";
  var now = new Date();
  var year = Number(Utilities.formatDate(now, tz, "yyyy"));

  // 1. Sheet Transaksi
  if (!ss.getSheetByName("Transaksi")) {
    var txSheet = ss.insertSheet("Transaksi");
    txSheet.getRange("A1").setValue("CATATAN TRANSAKSI PENGELUARAN").setFontWeight("bold").setFontSize(13);
    txSheet.getRange("A2").setValue("Data transaksi otomatis diisi oleh Bot WhatsApp mulai baris ke-6.");
    var headers = [["Timestamp", "Tanggal", "Item", "Kategori", "Nominal", "Catatan", "Teks Asli", "Pengirim"]];
    txSheet.getRange("A5:H5").setValues(headers).setFontWeight("bold").setBackground("#e8f0fe");
    txSheet.getRange("B6:B1000").setNumberFormat("yyyy-mm-dd");
    txSheet.getRange("E6:E1000").setNumberFormat("#,##0");
    txSheet.setFrozenRows(5);
  }

  // 2. Sheet Ringkasan
  if (!ss.getSheetByName("Ringkasan")) {
    var ringSheet = ss.insertSheet("Ringkasan");
    ringSheet.getRange("B2").setValue("RINGKASAN KEUANGAN BULANAN").setFontWeight("bold").setFontSize(13);
    ringSheet.getRange("B4").setValue("Bulan Aktif").setFontWeight("bold");
    ringSheet.getRange("C4").setFormula("=DATE(YEAR(TODAY()), MONTH(TODAY()), 1)").setNumberFormat("mmmm yyyy");
    ringSheet.getRange("B6").setValue("Total Anggaran").setFontWeight("bold");
    ringSheet.getRange("C6").setFormula("=Anggaran!C20").setNumberFormat("#,##0");
    ringSheet.getRange("B7").setValue("Total Aktual").setFontWeight("bold");
    ringSheet.getRange("C7").setFormula("=Anggaran!D20").setNumberFormat("#,##0");
    ringSheet.getRange("B8").setValue("Sisa Anggaran").setFontWeight("bold");
    ringSheet.getRange("C8").setFormula("=Anggaran!E20").setNumberFormat("#,##0");
    ringSheet.getRange("B10").setValue("Evaluasi Otomatis").setFontWeight("bold");
    ringSheet.getRange("B11").setFormula(
      '=IF(Anggaran!C20=0, "Silakan isi anggaran bulanan Anda di sheet Anggaran.", ' +
      'IF(Anggaran!D20<=Anggaran!C20, "Pengeluaran bulan ini masih dalam batas anggaran.", ' +
      '"Pengeluaran bulan ini melebihi anggaran sebesar Rp" & TEXT(Anggaran!D20-Anggaran!C20, "#,##0") & "."))'
    );
  }

  // 3. Sheet Anggaran
  if (!ss.getSheetByName("Anggaran")) {
    var angSheet = ss.insertSheet("Anggaran");
    angSheet.getRange("B2").setValue("PENGATURAN ANGGARAN & PEMASUKAN BULANAN").setFontWeight("bold").setFontSize(13);
    angSheet.getRange("B3").setValue("Silakan sesuaikan nama kategori (B11:B18), anggaran bulanan (C11:C18), dan target tabungan di tabel bawah (B55:E66).");

    // Ringkasan atas (Baris 4-5)
    angSheet.getRange("C4").setValue("Rencana Pemasukan").setFontWeight("bold");
    angSheet.getRange("E4").setValue("Pemasukan Aktual").setFontWeight("bold");
    angSheet.getRange("G4").setValue("Target Tabungan").setFontWeight("bold");
    angSheet.getRange("C5").setFormula("=IFERROR(INDEX(C55:C66, MATCH(Ringkasan!C4, B55:B66, 0)), 0)").setNumberFormat("#,##0");
    angSheet.getRange("E5").setFormula("=IFERROR(INDEX(D55:D66, MATCH(Ringkasan!C4, B55:B66, 0)), 0)").setNumberFormat("#,##0");
    angSheet.getRange("G5").setFormula("=IFERROR(INDEX(E55:E66, MATCH(Ringkasan!C4, B55:B66, 0)), 0)").setNumberFormat("#,##0");

    // Tabel Kategori (Baris 10-20)
    angSheet.getRange("B10:H10").setValues([["Kategori", "Anggaran", "Aktual", "Sisa", "Persen", "", "Status"]])
      .setFontWeight("bold").setBackground("#e8f0fe");

    var defaultCategories = [
      "Makanan & Minuman",
      "Transportasi",
      "Hunian & Utilitas",
      "Tagihan & Langganan",
      "Kebutuhan Harian",
      "Belanja & Hiburan",
      "Kesehatan",
      "Lain-lain"
    ];

    for (var i = 0; i < defaultCategories.length; i++) {
      var r = 11 + i;
      angSheet.getRange(r, 2).setValue(defaultCategories[i]);
      angSheet.getRange(r, 3).setValue(0).setNumberFormat("#,##0");
      angSheet.getRange(r, 4).setFormula(
        '=SUMIFS(Transaksi!$E$6:$E, Transaksi!$D$6:$D, B' + r + ', Transaksi!$B$6:$B, ">="&Ringkasan!$C$4, Transaksi!$B$6:$B, "<="&EOMONTH(Ringkasan!$C$4, 0))'
      ).setNumberFormat("#,##0");
      angSheet.getRange(r, 5).setFormula("=C" + r + "-D" + r).setNumberFormat("#,##0");
      angSheet.getRange(r, 6).setFormula("=IF(C" + r + ">0, D" + r + "/C" + r + ", 0)").setNumberFormat("0%");
      angSheet.getRange(r, 8).setFormula('=IF(C' + r + '=0, "Belum Diatur", IF(D' + r + '>C' + r + ', "Melebihi", "Aman"))');
    }

    angSheet.getRange("B20").setValue("TOTAL").setFontWeight("bold");
    angSheet.getRange("C20").setFormula("=SUM(C11:C18)").setFontWeight("bold").setNumberFormat("#,##0");
    angSheet.getRange("D20").setFormula("=SUM(D11:D18)").setFontWeight("bold").setNumberFormat("#,##0");
    angSheet.getRange("E20").setFormula("=SUM(E11:E18)").setFontWeight("bold").setNumberFormat("#,##0");

    // Tabel Pemasukan & Target Tabungan 12 Bulan (Baris 54-66)
    angSheet.getRange("B54:E54").setValues([["Bulan", "Rencana Pemasukan", "Pemasukan Aktual", "Target Tabungan"]])
      .setFontWeight("bold").setBackground("#e8f0fe");
    for (var m = 0; m < 12; m++) {
      var mr = 55 + m;
      angSheet.getRange(mr, 2).setValue(new Date(year, m, 1)).setNumberFormat("mmmm yyyy");
      angSheet.getRange(mr, 3).setValue(0).setNumberFormat("#,##0");
      angSheet.getRange(mr, 4).setValue(0).setNumberFormat("#,##0");
      angSheet.getRange(mr, 5).setValue(0).setNumberFormat("#,##0");
    }
  }
}
