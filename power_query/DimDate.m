let
    Clean = (x as nullable text) as nullable text => if x = null then null else Text.Combine(List.Select(Text.Split(Text.Trim(x), " "), each _ <> ""), " "),
    FixHeaders = (t as table, canon as list) as table =>
        let
            mapped = List.Transform(Table.ColumnNames(t), (c) =>
                let k = Clean(Text.Replace(c, "#(feff)", ""))
                in {c, List.First(List.Select(canon, each Text.Lower(_) = Text.Lower(k)), k)})
        in Table.RenameColumns(t, mapped),
    ToDate = (t as nullable text) as nullable date =>
        let s = Clean(t)
        in if s = null or Text.Length(s) < 10 then null
           else try Date.FromText(Text.Replace(Text.Start(s, 10), "/", "-"), [Format = "yyyy-MM-dd", Culture = "en-US"]) otherwise null,
    IsoWeek = (d as date) as number =>
        let th = Date.AddDays(d, 3 - Date.DayOfWeek(d, Day.Monday))
        in Number.RoundDown((Date.DayOfYear(th) - 1) / 7) + 1,
    Source = Csv.Document(File.Contents("E:\power bi project\python_cleaned_csvs\Date_cleaned.csv"), [Delimiter = ",", Columns = 6, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Headers = FixHeaders(Promoted, {"Date", "Month", "Month Number", "Quarter", "Year", "ISO Week Number"}),
    Existing = List.Select(List.Transform(Table.Column(Headers, "Date"), ToDate), each _ <> null),
    StartDate = #date(Date.Year(List.Min(Existing)), 1, 1),
    EndDate = #date(Date.Year(List.Max(Existing)), 12, 31),
    Calendar = List.Dates(StartDate, Duration.Days(EndDate - StartDate) + 1, #duration(1, 0, 0, 0)),
    Base = Table.TransformColumnTypes(Table.FromList(Calendar, Splitter.SplitByNothing(), {"Date"}, null, ExtraValues.Error), {{"Date", type date}}),
    AddMonth = Table.AddColumn(Base, "Month", each Date.MonthName([Date], "en-US"), type text),
    AddMonthNo = Table.AddColumn(AddMonth, "Month Number", each Date.Month([Date]), Int64.Type),
    AddQuarter = Table.AddColumn(AddMonthNo, "Quarter", each "Q" & Text.From(Date.QuarterOfYear([Date])), type text),
    AddYear = Table.AddColumn(AddQuarter, "Year", each Date.Year([Date]), Int64.Type),
    AddWeek = Table.AddColumn(AddYear, "ISO Week Number", each IsoWeek([Date]), Int64.Type),
    Result = Table.Distinct(AddWeek)
in
    Result