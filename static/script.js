
const uploadForm = document.getElementById("uploadForm");

const drawingInput = document.getElementById("drawing");
const datasheetInput = document.getElementById("datasheet");

const drawingName = document.getElementById("drawingName");
const datasheetName = document.getElementById("datasheetName");

const submitBtn = document.getElementById("submitBtn");
const statusBox = document.getElementById("status");
const resultSection = document.getElementById("resultSection");


/* --------------------------------
   DISPLAY SELECTED FILE NAMES
-------------------------------- */

drawingInput.addEventListener("change", () => {
    drawingName.textContent =
        drawingInput.files[0]?.name || "No file selected";
});

datasheetInput.addEventListener("change", () => {
    datasheetName.textContent =
        datasheetInput.files[0]?.name || "No file selected";
});


/* --------------------------------
   DISPLAY STATUS MESSAGE
-------------------------------- */

function showStatus(message, type = "info") {
    statusBox.textContent = message;
    statusBox.className = `status-message ${type}`;
    statusBox.hidden = false;
}


/* --------------------------------
   CREATE TABLE CELL SAFELY
-------------------------------- */

function addCell(row, value) {
    const cell = document.createElement("td");
    cell.textContent = value ?? "—";
    row.appendChild(cell);
}


/* --------------------------------
   CREATE STATUS LABEL
-------------------------------- */

function createStatusLabel(status) {
    const label = document.createElement("span");

    const normalized = String(status || "not specified")
        .toLowerCase();

    label.className = "status-label";

    if (normalized === "documented") {
        label.classList.add("documented");
    } else if (normalized === "inferred") {
        label.classList.add("inferred");
    } else {
        label.classList.add("unspecified");
    }

    label.textContent = status || "Not specified";

    return label;
}


/* --------------------------------
   DISPLAY MANUFACTURING FLOWCHART
-------------------------------- */


function displayProcessFlow(steps) {

    const container = document.getElementById("processFlow");
    const count = document.getElementById("operationCount");
    const detailsPanel = document.getElementById("operationDetails");

    container.replaceChildren();
    detailsPanel.hidden = true;

    if (!Array.isArray(steps) || steps.length === 0) {
        container.textContent = "No manufacturing operations returned.";
        count.textContent = "0 operations";
        return;
    }

    count.textContent =
        `${steps.length} operations · click one for detail`;

    steps.forEach((step, index) => {

        const operationNumber =
            Number(step.step) || index + 1;

        const operationCode = step.operation_code ||
            `OP ${String(operationNumber * 10).padStart(2, "0")}`;

        const capacity = (
            step.capacity_status || "not_assessed"
        ).toLowerCase();

        const card = document.createElement("button");

        card.type = "button";
        card.className = "process-node";

        if (capacity === "new_machine") {
            card.classList.add("new-machine");
        } else if (capacity === "existing_capacity") {
            card.classList.add("existing-capacity");
        } else {
            card.classList.add("not-assessed");
        }

        card.setAttribute(
            "aria-label",
            `${operationCode}: ${step.operation || "Operation"}`
        );

        const code = document.createElement("div");
        code.className = "operation-code";
        code.textContent = operationCode;

        const name = document.createElement("div");
        name.className = "operation-name";
        name.textContent = step.operation || "Unnamed operation";

        const category = document.createElement("div");
        category.className = "operation-category";
        category.textContent = step.category || "Manufacturing";

        card.appendChild(code);
        card.appendChild(name);
        card.appendChild(category);

        card.addEventListener("click", () => {

            document.getElementById("detailOperationTitle").textContent =
                step.operation || "Operation Details";

            document.getElementById("detailCode").textContent =
                operationCode;

            document.getElementById("detailCategory").textContent =
                step.category || "Not specified";

            document.getElementById("detailCapacity").textContent =
                capacity.replace(/_/g, " ");

            document.getElementById("detailDescription").textContent =
                step.details || step.operation || "Not specified";

            document.getElementById("detailRemarks").textContent =
                step.remarks || "No additional remarks.";

            detailsPanel.hidden = false;

            detailsPanel.scrollIntoView({
                behavior: "smooth",
                block: "nearest"
            });
        });

        container.appendChild(card);
    });
}


/* Close operation details */

document.getElementById("closeOperationDetails")
    .addEventListener("click", () => {

        document.getElementById("operationDetails").hidden = true;

    });



/* --------------------------------
   DISPLAY TECHNICAL SPECIFICATIONS
-------------------------------- */

function displaySpecifications(specifications) {

    const table = document.getElementById("specificationsTable");

    table.replaceChildren();

    if (!Array.isArray(specifications) ||
        specifications.length === 0) {

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 4;
        cell.textContent = "No technical specifications returned.";

        row.appendChild(cell);
        table.appendChild(row);

        return;
    }

    specifications.forEach(spec => {

        const row = document.createElement("tr");

        addCell(row, spec.parameter);
        addCell(row, spec.value);

        const statusCell = document.createElement("td");
        statusCell.appendChild(createStatusLabel(spec.status));
        row.appendChild(statusCell);

        addCell(row, spec.remarks);

        table.appendChild(row);
    });
}


/* --------------------------------
   DISPLAY ITEMS TO CONFIRM
-------------------------------- */

function displayItemsToConfirm(items) {

    const table = document.getElementById("confirmationTable");

    table.replaceChildren();

    if (!Array.isArray(items) || items.length === 0) {

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 3;
        cell.textContent = "No additional confirmation items returned.";

        row.appendChild(cell);
        table.appendChild(row);

        return;
    }

    items.forEach(item => {

        const row = document.createElement("tr");

        addCell(row, item.parameter);
        addCell(row, item.value);
        addCell(row, item.remarks);

        table.appendChild(row);
    });
}


/* --------------------------------
   DISPLAY COMPLETE AI REPORT
-------------------------------- */

function displayReport(result) {

    displayProcessFlow(result.process_flow);

    displaySpecifications(
        result.technical_specifications
    );

    displayItemsToConfirm(
        result.items_to_confirm
    );

    document.getElementById("conclusion").textContent =
        result.overall_conclusion || "No conclusion provided.";

    resultSection.hidden = false;
}


/* --------------------------------
   SUBMIT PDF FILES FOR AI ANALYSIS
-------------------------------- */

uploadForm.addEventListener("submit", async (event) => {

    event.preventDefault();

    const drawing = drawingInput.files[0];
    const datasheet = datasheetInput.files[0];

    if (!drawing || !datasheet) {
        showStatus("Please select both PDF files.", "error");
        return;
    }

    const pdfFiles = [drawing, datasheet];

    for (const file of pdfFiles) {

        if (!file.name.toLowerCase().endsWith(".pdf")) {
            showStatus("Only PDF files are allowed.", "error");
            return;
        }

        if (file.size > 25 * 1024 * 1024) {
            showStatus(
                "Each PDF must be smaller than 25 MB.",
                "error"
            );
            return;
        }
    }

    const formData = new FormData();

    formData.append("drawing", drawing);
    formData.append("datasheet", datasheet);

    submitBtn.disabled = true;
    submitBtn.textContent = "Analysing...";

    resultSection.hidden = true;

    showStatus(
        "AI analysis is in progress. Please wait...",
        "info"
    );

    try {

        const response = await fetch("/api/analyze", {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(
                data.error || "AI analysis failed."
            );
        }

        displayReport(data.result);

        showStatus(
            "AI analysis completed successfully.",
            "success"
        );

        resultSection.scrollIntoView({
            behavior: "smooth",
            block: "start"
        });

    } catch (error) {

        showStatus(
            error.message || "An unexpected error occurred.",
            "error"
        );

    } finally {

        submitBtn.disabled = false;
        submitBtn.textContent = "Run AI Analysis";
    }
});
