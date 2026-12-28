#include "endurance-scheduler.h"

#include "ns3/double.h"
#include "ns3/log.h"
#include "ns3/simulator.h"

#include <algorithm>
#include <cmath>
#include <vector>

namespace ns3
{

NS_LOG_COMPONENT_DEFINE("NrMacSchedulerOfdmaEndurance");
NS_OBJECT_ENSURE_REGISTERED(NrMacSchedulerOfdmaEndurance);

namespace
{
constexpr uint32_t NEW_FILE_BYTES = 10000; // smaller growth is only protocol overhead
}

TypeId
NrMacSchedulerOfdmaEndurance::GetTypeId()
{
    static TypeId tid =
        TypeId("ns3::NrMacSchedulerOfdmaEndurance")
            .SetParent<NrMacSchedulerOfdmaPF>()
            .AddConstructor<NrMacSchedulerOfdmaEndurance>()
            .AddAttribute("UsableEnergy",
                          "Battery energy available for the flight, in joules",
                          DoubleValue(0),
                          MakeDoubleAccessor(&NrMacSchedulerOfdmaEndurance::m_usableEnergyJ),
                          MakeDoubleChecker<double>(0))
            .AddAttribute("Power",
                          "Hover plus radio power, in watts",
                          DoubleValue(1420),
                          MakeDoubleAccessor(&NrMacSchedulerOfdmaEndurance::m_powerW),
                          MakeDoubleChecker<double>(1e-3))
            .AddAttribute("TakeOff",
                          "When the battery starts to drain",
                          TimeValue(Seconds(0)),
                          MakeTimeAccessor(&NrMacSchedulerOfdmaEndurance::m_takeOff),
                          MakeTimeChecker())
            .AddAttribute("AdmissionPeriod",
                          "How often the protected set is chosen again",
                          TimeValue(MilliSeconds(100)),
                          MakeTimeAccessor(&NrMacSchedulerOfdmaEndurance::m_admissionPeriod),
                          MakeTimeChecker())
            .AddAttribute("RatePeriod",
                          "How often the smoothed rate is updated",
                          TimeValue(MilliSeconds(10)),
                          MakeTimeAccessor(&NrMacSchedulerOfdmaEndurance::m_ratePeriod),
                          MakeTimeChecker())
            .AddAttribute("SafetyMargin",
                          "Share of the remaining time that is kept free",
                          DoubleValue(0.05),
                          MakeDoubleAccessor(&NrMacSchedulerOfdmaEndurance::m_safetyMargin),
                          MakeDoubleChecker<double>(0, 1))
            .AddAttribute("FinishBias",
                          "Preference for downloads close to the end: 0 is none, 1 is SRPT",
                          DoubleValue(0.25),
                          MakeDoubleAccessor(&NrMacSchedulerOfdmaEndurance::m_finishBias),
                          MakeDoubleChecker<double>(0, 1))
            .AddAttribute("RateSmoothing",
                          "Weight of the newest rate in the smoothed rate",
                          DoubleValue(0.02),
                          MakeDoubleAccessor(&NrMacSchedulerOfdmaEndurance::m_rateSmoothing),
                          MakeDoubleChecker<double>(0, 1))
            .AddAttribute("SymbolsPerSecond",
                          "Downlink data symbols per second in the TDD pattern",
                          DoubleValue(20400),
                          MakeDoubleAccessor(&NrMacSchedulerOfdmaEndurance::m_symbolsPerSecond),
                          MakeDoubleChecker<double>(0));
    return tid;
}

Time
NrMacSchedulerOfdmaEndurance::GetRemaining() const
{
    const double flown = (Simulator::Now() - m_takeOff).GetSeconds();
    return Seconds(std::max(0.0, m_usableEnergyJ / m_powerW - std::max(0.0, flown)));
}

NrMacSchedulerNs3::BeamSymbolMap
NrMacSchedulerOfdmaEndurance::AssignDLRBG(uint32_t symAvail, const ActiveUeMap& activeDl) const
{
    const Time now = Simulator::Now();
    const bool cqiTick = now - m_lastRateUpdate >= m_ratePeriod;
    if (cqiTick)
    {
        m_lastRateUpdate = now;
    }
    UpdateRates(activeDl, cqiTick);

    bool newFile = false;
    for (const auto& [beam, users] : activeDl)
    {
        for (const auto& [ue, request] : users)
        {
            auto& state = m_users[ue->m_rnti];
            const uint32_t queue = ue->GetTotalDlBuffer();
            newFile = newFile || queue > state.lastQueue + NEW_FILE_BYTES;
            state.lastQueue = queue;
        }
    }
    if (newFile || now - m_lastAdmission >= m_admissionPeriod)
    {
        m_lastAdmission = now;
        Admit(activeDl);
    }
    Score(activeDl);
    return NrMacSchedulerOfdmaPF::AssignDLRBG(symAvail, activeDl);
}

void
NrMacSchedulerOfdmaEndurance::UpdateRates(const ActiveUeMap& activeDl, bool cqiTick) const
{
    const uint32_t resourceBlocks = GetBandwidthInRbg() * GetNumRbPerRbg();
    for (const auto& [beam, users] : activeDl)
    {
        for (const auto& [ue, request] : users)
        {
            const auto [it, isNew] = m_users.try_emplace(ue->m_rnti);
            const double bytesPerSymbol =
                m_dlAmc->GetPayloadSize(ue->m_dlMcs, ue->m_dlRank, resourceBlocks);
            const double rate = bytesPerSymbol * 8 * m_symbolsPerSecond;
            it->second.nowBps = rate;
            if (!isNew && !cqiTick)
            {
                continue;
            }
            const double weight = isNew ? 1.0 : m_rateSmoothing;
            it->second.rateBps = (1 - weight) * it->second.rateBps + weight * rate;
        }
    }
}

void
NrMacSchedulerOfdmaEndurance::Admit(const ActiveUeMap& activeDl) const
{
    std::vector<std::pair<double, uint16_t>> need; // seconds of the whole cell, user
    for (const auto& [beam, users] : activeDl)
    {
        for (const auto& [ue, request] : users)
        {
            const double rate = m_users.at(ue->m_rnti).rateBps;
            if (rate > 0)
            {
                need.emplace_back(ue->GetTotalDlBuffer() * 8.0 / rate, ue->m_rnti);
            }
        }
    }
    std::sort(need.begin(), need.end());

    m_protected.clear();
    double budget = GetRemaining().GetSeconds() * (1 - m_safetyMargin);
    for (const auto& [seconds, rnti] : need)
    {
        if (seconds > budget)
        {
            break; // sorted, so nobody after this fits either
        }
        budget -= seconds;
        m_protected.insert(rnti);
    }
    NS_LOG_INFO("remaining " << GetRemaining().As(Time::S) << ", protected " << m_protected.size()
                             << " of " << need.size());
}

void
NrMacSchedulerOfdmaEndurance::Score(const ActiveUeMap& activeDl) const
{
    for (const auto& [beam, users] : activeDl)
    {
        for (const auto& [ue, request] : users)
        {
            auto& state = m_users.at(ue->m_rnti);
            const double queueBits = std::max(ue->GetTotalDlBuffer(), 1U) * 8.0;
            if (m_protected.count(ue->m_rnti) > 0)
            {
                const double need = queueBits / state.rateBps;
                state.score = state.nowBps / state.rateBps / std::pow(need, m_finishBias);
            }
            else
            {
                state.score = state.nowBps / queueBits;
            }
        }
    }
}

std::function<bool(const NrMacSchedulerNs3::UePtrAndBufferReq& lhs,
                   const NrMacSchedulerNs3::UePtrAndBufferReq& rhs)>
NrMacSchedulerOfdmaEndurance::GetUeCompareDlFn() const
{
    return [this](const UePtrAndBufferReq& lhs, const UePtrAndBufferReq& rhs) {
        const bool left = m_protected.count(lhs.first->m_rnti) > 0;
        const bool right = m_protected.count(rhs.first->m_rnti) > 0;
        return left == right ? m_users.at(lhs.first->m_rnti).score >
                                   m_users.at(rhs.first->m_rnti).score
                             : left;
    };
}

} // namespace ns3
